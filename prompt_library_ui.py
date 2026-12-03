"""Read-only local browser for the prompt library."""

from datetime import date
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from prompt_library_sources import evidence, examples_for


STYLE = """
:root { color-scheme: light; --paper:#f8f5ee; --ink:#242522; --muted:#5c625a;
  --edge:#ded9cc; --accent:#315433; --tint:#e7eddf; --panel:#fffdf8; }
* { box-sizing:border-box; }
body { margin:0; background:var(--paper); color:var(--ink); font:16px/1.55 "Avenir Next",Verdana,sans-serif; }
header, main { max-width:1240px; margin:auto; }
header { display:flex; align-items:baseline; gap:20px; padding:28px 36px 20px; }
header h1 { margin:0; font:normal 34px/1.1 Georgia,serif; letter-spacing:-.045em; }
header p { margin:0; color:var(--muted); font-size:13px; }
main { display:grid; grid-template-columns:minmax(245px,310px) minmax(0,1fr); border-top:1px solid var(--edge); }
nav { padding:24px 20px 26px 36px; border-right:1px solid var(--edge); overflow-wrap:anywhere; }
form { display:flex; gap:6px; margin-bottom:18px; }
input, button { font:inherit; border:1px solid var(--edge); border-radius:5px; }
input { min-width:0; width:100%; padding:8px 10px; color:inherit; background:var(--panel); }
button { white-space:nowrap; cursor:pointer; background:var(--panel); color:var(--accent); padding:7px 10px; }
button:hover { background:var(--tint); }
a:focus-visible, input:focus-visible, button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
ul { list-style:none; padding:0; margin:0; }
li + li { margin-top:4px; }
li a { display:flex; align-items:baseline; gap:12px; justify-content:space-between; color:inherit;
  padding:10px; text-decoration:none; border-radius:5px; font-weight:500; }
li a:hover { background:#efebe2; }
li a[aria-current=true] { background:var(--tint); color:var(--accent); font-weight:600; }
.count { color:var(--muted); font-size:13px; white-space:nowrap; }
.library-switch { display:flex; flex-wrap:wrap; gap:5px; margin-bottom:14px; }
.library-switch a { border:1px solid var(--edge); border-radius:5px; color:var(--accent);
  font-size:13px; padding:5px 9px; text-decoration:none; }
.library-switch a:hover, .library-switch a[aria-current=true] { background:var(--tint); }
.library-switch a[aria-current=true] { border-color:var(--accent); font-weight:600; }
article { padding:34px clamp(24px,5vw,68px) 52px; overflow-wrap:anywhere; }
article h2 { margin:0; max-width:680px; font:normal clamp(30px,4vw,48px)/1.1 Georgia,serif; letter-spacing:-.04em; }
article > p { max-width:64ch; color:var(--muted); }
h3 { margin:0; font-size:15px; }
section { margin-top:28px; }
.template { background:var(--panel); border:1px solid var(--edge); border-radius:8px; overflow:hidden; }
.template header { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:10px 16px; border-bottom:1px solid var(--edge); }
pre { margin:0; white-space:pre-wrap; overflow-wrap:anywhere; padding:18px 16px; font:14px/1.65 ui-monospace,monospace; }
.skills { color:var(--accent); font:13px/1.6 ui-monospace,monospace; }
blockquote { margin:10px 0 0; padding:10px 14px; border-left:2px solid var(--edge); white-space:pre-wrap; }
.provenance { display:block; color:var(--muted); margin-top:5px; font-size:12px; }
.match { color:var(--muted); font-size:13px; }
@media (max-width:730px) {
  header { padding:20px; }
  main { grid-template-columns:minmax(0,1fr); }
  nav { padding:16px 20px; border-right:0; border-bottom:1px solid var(--edge); }
  ul { max-height:190px; overflow:auto; }
  article { padding:26px 20px 42px; }
}
"""

SCRIPT = """
const button = document.querySelector('#copy');
if (button) button.addEventListener('click', async () => {
  const template = document.querySelector('#template');
  try {
    await navigator.clipboard.writeText(template.textContent);
    button.textContent = 'Copied';
  } catch {
    const range = document.createRange();
    range.selectNodeContents(template);
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    button.textContent = 'Selected for copying';
  }
});
"""


def details(group, match):
    skills = ", ".join(group["skills"])
    skills_section = f'<section><h3>Linked skills</h3><p class="skills">{escape(skills)}</p></section>' if skills else ""
    prompts = group["prompts"]
    counts = evidence(prompts)
    badges = [f"{counts['occurrences']} occurrences", f"{counts['human_sessions']} confirmed human sessions"]
    labels = {"spawned": "spawned", "scripted": "scripted", "unknown": "unknown origin"}
    badges.extend(f"{counts['sources'][kind]} {label}" for kind, label in labels.items() if kind in counts["sources"])
    if not counts["occurrences"]:
        badges = []
    matched = (f'<p class="match">Matched {escape(match["field"])} · {escape(match["snippet"])}</p>'
               if match else "")
    family = group.get("family")
    family_label = (f'<p class="match">{escape(family or "Browse only")}</p>'
                    if family is not None else "")
    examples = []
    for prompt in examples_for(prompts, len(prompts)):
        source = prompt.get("representative_source", {})
        metadata = [source.get("origin", "unknown")]
        if source.get("timestamp"):
            metadata.append(source["timestamp"][:10])
        if source.get("project"):
            metadata.append(Path(source["project"]).name or source["project"])
        if source.get("session_id"):
            metadata.append(f"session {source['session_id'][:8]}")
        provenance = f'<small class="provenance">{escape(" · ".join(metadata))}</small>' if source else ""
        examples.append(f"<blockquote>{escape(prompt['text'])}{provenance}</blockquote>")
    return f"""
      <h2>{escape(group['title'])}</h2>
      {family_label}
      <p>{escape(group['when'])}</p>
      {matched}
      <p class="match">{escape(" · ".join(badges))}</p>
      <section class="template">
        <header><h3>Template</h3><button id="copy" type="button" aria-live="polite">Copy template</button></header>
        <pre id="template">{escape(group['template'])}</pre>
      </section>
      {skills_section}
      <section><h3>Original prompts ({len(prompts)})</h3>{"".join(examples)}</section>
    """


def library_choices(library):
    choices = {"hourly": ("Hourly", library)}
    if library.name == "library.json":
        for path in sorted(library.parent.glob("library-????-??.json"), reverse=True):
            month = path.stem.removeprefix("library-")
            try:
                label = date.fromisoformat(month + "-01").strftime("%B %Y")
            except ValueError:
                continue
            if path.is_file() and not path.is_symlink():
                choices[month] = (label, path)
    return choices


def library_switch(choices, active, query):
    if len(choices) < 2:
        return ""
    links = []
    for key, (label, _) in choices.items():
        url = escape("/?" + urlencode({"library": key, "q": query}))
        current = ' aria-current="true"' if key == active else ""
        links.append(f'<a href="{url}"{current}>{escape(label)}</a>')
    return f'<div class="library-switch" role="group" aria-label="Library">{"".join(links)}</div>'


def render(groups, query, selected, search, explain, choices, active, message=""):
    matches = (search(groups, query, len(groups), distinct_families=False, include_browse_only=True)
               if query.strip() else groups)
    positions = {id(group): index for index, group in enumerate(groups)}
    group = next((group for group in matches if str(positions[id(group)]) == selected),
                 matches[0] if matches else None)
    rows = []
    for match in matches:
        url = escape("/?" + urlencode({"library": active, "q": query,
                                       "group": positions[id(match)]}), quote=True)
        current = ' aria-current="true"' if match is group else ""
        count = len(match["prompts"])
        rows.append(f'<li><a href="{url}"{current}>{escape(match["title"])}'
                    f'<span class="count" aria-label="{count} prompts">{count}</span></a></li>')
    if not message:
        message = "No groups match this search." if query.strip() else "No prompt groups yet."
    heading = f"{len(matches)} of {len(groups)} groups" if query.strip() else f"{len(groups)} groups"
    content = details(group, explain(group, query) if query.strip() else None) if group else f"<p>{escape(message)}</p>"
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prompt Library</title><style>{STYLE}</style></head>
<body>
<header><h1>Prompt Library</h1><p>{heading}</p></header>
<main>
<nav aria-label="Prompt groups">
  {library_switch(choices, active, query)}
  <form action="/" role="search">
    <input type="hidden" name="library" value="{escape(active, quote=True)}">
    <input type="search" name="q" aria-label="Search groups" placeholder="Search groups" value="{escape(query, quote=True)}">
    <button>Search</button>
  </form>
  <ul>{''.join(rows)}</ul>
</nav>
<article>{content}</article>
</main>
<script>{SCRIPT}</script>
</body></html>"""


def serve(library, port, search, explain):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # Search terms can be private.
            pass

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(403)
                return
            request = urlsplit(self.path)
            if request.path != "/":
                self.send_error(404)
                return
            params = parse_qs(request.query)
            choices = library_choices(library)
            active = params.get("library", ["hourly"])[0]
            if active not in choices:
                self.send_error(404)
                return
            _, selected_library = choices[active]
            try:
                groups = json.loads(selected_library.read_text(encoding="utf-8"))["groups"]
                message = ""
            except FileNotFoundError:
                groups, message = [], "No library yet. Run prompt-library refresh, then reload this page."
            except (OSError, ValueError, KeyError):
                groups, message = [], "The library could not be read. Refresh it, then reload this page."
            body = render(groups, params.get("q", [""])[0], params.get("group", [""])[0],
                          search, explain, choices, active, message).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Prompt Library: http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
