# Security and retention

This is a private single-operator tool. Bind the API and development server to loopback. Configure a unique STUDIO_PASSWORD before any network use, including use behind a proxy. HTTP Basic covers the dashboard, API, media, progress feed and docs. Use HTTPS on a trusted private network and forward the original Host header. Keep STUDIO_HOSTS restricted to the actual hostnames. Disable proxy header trust for direct serving. An empty password permits direct loopback development clients only. Never expose Vite, PostgreSQL or Redis to the network.

Place secrets in an untracked .env with restrictive permissions. Do not reuse a platform password. No OAuth credentials are needed. Job logs record identifiers and failure types. Decoder stderr and local paths are withheld from job responses.

Only local multipart files with supported extensions and bounded length are accepted. The API generates UUID storage paths. FFprobe inspects actual streams before a file becomes available. Worker commands use argument arrays, an input format allowlist and local file protocols. Keep FFmpeg patched, use a dedicated media root and restrict filesystem access to the application owner. Do not mount arbitrary directories containing other private data.

MAX_UPLOAD_MB limits a single upload and MAX_STORAGE_MB limits media storage in MiB. Allow extra disk space for HTTP spooling and active renders. The worker checks usage while encoding and discards over-limit output. RETENTION_DAYS defaults to 30 and controls cleanup of stale upload and rendering scratch files when the API starts. Set it to 0 to disable cleanup. Persistent originals, failed imports, versions and exports remain for manual management. Back up the database, configuration and media together as described in [Deployment](DEPLOYMENT.md).

There are no remote imports, untrusted URL fetchers, AI actions or publication endpoints in this milestone.
