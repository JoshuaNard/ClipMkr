"""Check the offline prompt grammar and the deterministic cut assembler."""

from datetime import UTC, date, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from studio import planner, sources
from studio.intent import LocalInterpreter
from studio.schemas import EditSpec, PromptInput

NOW = datetime(2026, 1, 5, 2, tzinfo=UTC)  # 21:00 on 4 January in New York


def parse(prompt: str, **request: object) -> EditSpec:
    data = PromptInput.model_validate({"prompt": prompt, "timezone": "America/New_York", **request})
    return LocalInterpreter().parse(data, ["commons", "team"], NOW)


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        (
            "Make a 20-second punchy edit of Payton Pritchard.",
            dict(subject="Payton Pritchard", duration=20, style="punchy", source="auto"),
        ),
        (
            "Make me an edit of Jayson Tatum’s game last night against the Wizards, "
            "make sure to use the song Virginia Beach.",
            dict(
                subject="Jayson Tatum",
                opponent="Wizards",
                event_date=date(2026, 1, 3),
                song="Virginia Beach",
            ),
        ),
        (
            "cinematic highlights of Jaylen Brown vs the Knicks on 2026-01-02 set to Virginia Beach",
            dict(
                subject="Jaylen Brown",
                opponent="Knicks",
                event_date=date(2026, 1, 2),
                song="Virginia Beach",
                style="cinematic",
            ),
        ),
        ("Make an edit of crows from my library", dict(subject="crows", source="local")),
        (
            "Edit of Tatum from wikimedia, 15 seconds, clean",
            dict(subject="Tatum", source="commons", duration=15, style="clean"),
        ),
        ("Make a 2 min edit of Brown", dict(subject="Brown", duration=120)),
        ("Best plays from Jayson Tatum", dict(source="auto")),
        ("Tatum highlights from the Celtics game", dict(subject="Tatum", source="auto")),
        ("Make an edit from my clips of Tatum", dict(subject="Tatum", source="local")),
        ("Jrue Holiday with my soundtrack", dict(subject="Jrue Holiday", song=None)),
    ],
)
def test_parse_brief(prompt: str, expected: dict[str, object]) -> None:
    spec = parse(prompt).model_dump()
    assert {key: spec[key] for key in expected} == expected


@pytest.mark.parametrize(
    ("prompt", "request_fields", "message"),
    [
        ("make an edit", {}, "Name a subject"),
        ("Tatum yesterday and today", {}, "one game date"),
        ("Pritchard from https://evil.example", {}, "instead of a URL"),
        ("Pritchard from www.example.org", {}, "instead of a URL"),
        ("Pritchard, source: youtube", {}, "isn't configured"),
        ("Make a 5 min edit of Brown", {}, "between 1 and 120"),
        ("Pritchard from commons", {"source": "team"}, "conflicts"),
        ("Pritchard from commons", {"asset_ids": [uuid4()]}, "online source or the supplied"),
        ("Pritchard", {"timezone": "Mars/Base"}, "valid time zone"),
    ],
)
def test_reject_ambiguous_or_unsafe_briefs(
    prompt: str, request_fields: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        parse(prompt, **request_fields)


def test_selected_clips_restrict_to_library() -> None:
    assert parse("Pritchard", asset_ids=[uuid4()]).source == "local"


def video(duration: float) -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), duration=duration)


def test_assemble_alternates_sources_without_reusing_frames() -> None:
    a, b = video(10), video(10)
    spec = EditSpec(subject="x", duration=12, style="punchy")
    clips = planner.assemble([a, b], spec, [])
    assert sum(c.end - c.start for c in clips) == pytest.approx(12)
    assert [c.asset_id for c in clips[:4]] == [a.id, b.id, a.id, b.id]
    for asset in (a, b):
        ranges = [(c.start, c.end) for c in clips if c.asset_id == asset.id]
        assert all(prev[1] <= nxt[0] + 1e-9 for prev, nxt in zip(ranges, ranges[1:], strict=False))


def test_assemble_snaps_cuts_to_beats_and_stops_at_available_footage() -> None:
    spec = EditSpec(subject="x", duration=30, style="punchy")
    clips = planner.assemble([video(20)], spec, [1.8, 3.9, 6.1])
    assert clips[0].end == pytest.approx(1.8)
    assert clips[1].end - clips[0].end == pytest.approx(2.1)
    assert sum(c.end - c.start for c in clips) == pytest.approx(20)


def test_permission_follows_current_catalog_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    row = dict(
        source="team",
        title="Crows",
        url="https://media.example.org/clips/crows.mp4",
        creator="Elfix",
        license="CC0",
        permission="licensed",
    )
    asset = SimpleNamespace(provenance=row)
    assert planner.permitted(SimpleNamespace(provenance=None))
    monkeypatch.setenv("MEDIA_CATALOGS", '{"team": "https://media.example.org/clips/index.json"}')
    assert planner.permitted(asset)
    assert not planner.permitted(SimpleNamespace(provenance={**row, "extra": 1}))
    monkeypatch.setenv("MEDIA_CATALOGS", "{}")
    assert not planner.permitted(asset)
    assert sources.available() == ["commons"]


def test_captions_follow_cuts_in_output_time() -> None:
    a, b = uuid4(), uuid4()
    words = [[0.5, 0.8, "one"], [0.9, 1.2, "two"], [1.3, 1.6, "three"], [1.7, 2.0, "four"]]
    transcripts = {a: {"segments": [{"words": words}]}}
    clips = [
        planner.ClipSpec(asset_id=b, start=0, end=3),
        planner.ClipSpec(asset_id=a, start=0.8, end=1.8),
    ]
    result = [
        (round(c.start, 2), round(c.end, 2), c.text) for c in planner.captions(clips, transcripts)
    ]
    # "one" starts before the cut and "four" ends after it, so both are left out.
    assert result == [(3.1, 3.8, "two three")]


def test_moments_pick_loud_windows_without_overlap() -> None:
    loudness = [-50.0] * 100
    loudness[40:50] = [-10.0] * 10
    loudness[80:90] = [-20.0] * 10
    picks = planner.moments(100, {"loudness": loudness, "scenes": [41.0]}, 10, 2)
    assert picks == [(40.0, 50.0), (80.0, 90.0)]
    assert planner.moments(8, {"loudness": [], "scenes": []}, 10, 3) == [(0.0, 8)]


def test_selected_clips_need_no_subject() -> None:
    assert parse("30-second highlight edit", asset_ids=[uuid4()]).subject == "Highlights"
    with pytest.raises(ValueError, match="Name a subject"):
        parse("30-second highlight edit")


def test_long_games_contribute_their_loudest_moments_in_order() -> None:
    loudness = [-50.0] * 1000
    for loud in (100, 400, 700):
        loudness[loud : loud + 7] = [-5.0] * 7
    game = SimpleNamespace(
        id=uuid4(), duration=1000.0, analysis={"loudness": loudness, "scenes": []}
    )
    clips = planner.assemble([game], EditSpec(subject="x", duration=15, style="punchy"), [])
    # Each cut keeps five seconds of play before the crowd surges and 1.5 after;
    # the last one is trimmed from the front so the make still lands.
    assert [(c.start, c.end) for c in clips] == [(95, 101.5), (395, 401.5), (699.5, 701.5)]


def test_tracking_follows_plausible_ball_then_players() -> None:
    from studio import vision

    people = [(300.0, 500.0, 200.0), (500.0, 500.0, 200.0)]
    detections = [
        ([], 1000.0),  # ball found
        ([], 1050.0),  # ball moves a little: follow it
        (people, 1900.0),  # a 850-pixel jump is a false detection: use the players
        (people, None),
        (people, None),
    ]
    raw = vision.track(detections, 2000)
    # The false detection at x=0.95 never pulls the camera towards it.
    assert max(raw) < 0.55 and raw[-1] < raw[0]
    assert all(abs(b - a) <= 0.12 + 1e-9 for a, b in zip(raw, raw[1:], strict=False))


def test_compressed_broadcast_still_yields_a_full_edit() -> None:
    # Commentary keeps every second near -21 dB; reactions add only 3 dB.
    loudness = [-90.0] * 5 + [-21.0] * 995
    for surge in (200, 500):
        loudness[surge : surge + 3] = [-18.0] * 3
    windows = planner.reactions(1000, {"loudness": loudness}, 8)
    assert [s for s, _ in windows] == [195, 495]  # the fade-in at 5 s is ignored
    game = SimpleNamespace(id=uuid4(), duration=1000.0, analysis={"loudness": loudness})
    clips = planner.assemble([game], EditSpec(subject="x", duration=30, style="punchy"), [])
    assert sum(c.end - c.start for c in clips) == pytest.approx(30)
