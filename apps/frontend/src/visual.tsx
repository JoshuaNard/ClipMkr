/** Decorative timeline artwork. Never included in a render. */
export function TimelineArt() {
  return (
    <svg
      viewBox="0 0 600 260"
      className="timeline-art"
      aria-hidden="true"
      fill="none"
    >
      <defs>
        <linearGradient id="plate" x1="0" y1="1" x2="1" y2="0">
          <stop stopColor="#155ae8" />
          <stop offset="1" stopColor="#71aeff" />
        </linearGradient>
        <linearGradient id="shadow" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#3a87fb" />
          <stop offset="1" stopColor="#1143a6" />
        </linearGradient>
        <pattern
          id="perforation"
          width="16"
          height="6"
          patternUnits="userSpaceOnUse"
        >
          <rect width="8" height="6" rx="1.5" fill="#091b3e" opacity=".77" />
        </pattern>
        <pattern id="grid" width="38" height="38" patternUnits="userSpaceOnUse">
          <path d="M0 38V0H38" stroke="#86baff" opacity=".22" />
        </pattern>
      </defs>
      <g transform="translate(46 71) rotate(-12) skewX(-9)">
        <rect x="-90" y="-120" width="820" height="520" fill="url(#grid)" />
        <path d="M-30 11H690M-30 173H690" stroke="#69a6ff" opacity=".25" />
        {Array.from({ length: 63 }, (_, i) => (
          <path
            key={i}
            d={"M" + i * 10 + " 10v-" + (i % 5 === 0 ? 11 : 5)}
            stroke="#88b8ff"
            strokeOpacity=".55"
          />
        ))}
        {[-55, 147, 349, 551].map((x, i) => (
          <g
            key={x}
            opacity={i === 1 ? 1 : 0.65}
            transform={"translate(" + x + " 24)"}
          >
            <rect x="0" y="4" width="194" height="108" rx="8" fill="#113a8d" />
            <rect
              width="194"
              height="108"
              rx="8"
              fill={i === 1 ? "url(#plate)" : "url(#shadow)"}
              stroke="#a5cbff"
              strokeOpacity=".8"
            />
            <rect x="8" y="6" width="178" height="6" fill="url(#perforation)" />
            <rect
              x="8"
              y="96"
              width="178"
              height="6"
              fill="url(#perforation)"
            />
            {i === 1 ? (
              <path
                d="M86 36Q82 34 82 39V69Q82 74 86 72L114 56Q117 54 114 52Z"
                fill="white"
              />
            ) : (
              <path
                d="M0 86L64 39L93 62L132 31L194 79V90H0Z"
                fill="#90c1ff"
                opacity=".38"
              />
            )}
          </g>
        ))}
        <rect
          x="12"
          y="144"
          width="600"
          height="23"
          rx="5"
          fill="#154898"
          stroke="#467fda"
        />
        {Array.from({ length: 152 }, (_, i) => {
          const n =
            1 +
            Math.abs(
              Math.sin(i * 0.39) * Math.cos(i * 0.067) * Math.sin(i * 0.89),
            ) *
              9;
          return (
            <path
              key={i}
              d={"M" + (16 + i * 4) + " " + (156 - n) + "v" + n * 2}
              stroke="#81bdff"
              strokeWidth="1.7"
            />
          );
        })}
        <path d="M310 -14V184" stroke="#e9f4ff" strokeWidth="2" />
        <path d="M302 -15H318V-6L310 2L302 -6Z" fill="#e9f4ff" />
      </g>
    </svg>
  );
}
