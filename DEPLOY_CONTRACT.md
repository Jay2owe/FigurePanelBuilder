# Figure Panel Builder deploy contract

<!-- deploy-required-channels: ["local-fiji", "github-release", "zenodo", "imagej-update-site", "pypi"] -->

Bare `deploy` means a local Fiji candidate install only. It does not push Git
or publish any public channel. `publish` completes every channel below in order.

## Python release

FigurePanelBuilder has independent Fiji and Python versions. Use the [Python contract](python/DEPLOY_CONTRACT.md) for the Python-only preflight. A request to publish Python targets the Python source on GitHub, the linked researcher guide and PyPI only. Fiji-only releases follow the Fiji channels below. For a combined release apply both sets of gates and publish each changed component once. Keep the Java version, citation and update-site artifact unchanged during a Python-only release.

<!-- deploy-doc-surfaces: {"update":["CHANGELOG.md","README.md","CITATION.cff","README_AI.md","docs/FIJI.md","docs/Analysis.md","docs/Python.md","docs/Desktop.md","python/DEPLOY_CONTRACT.md","python/README.md","python/README_AI.md","python/FigurePanelBuilder_context.json","python/src/FigurePanelBuilder/README_AI.md","python/src/FigurePanelBuilder/FigurePanelBuilder_context.json","python/.claude/skills/**","python/.codex/skills/**"],"ignore":["docs/gui-screenshots/regenerate/**","docs/software-alignment.md","src/test/**","python/build/**","python/dist/**","python/src/*.egg-info/**","PUBLISHING_AUDIT.md","AGENTS.md","CLAUDE.md","graphify-out/**","python/AGENTS.md","python/CLAUDE.md","python/.claude/commands/**",".claude/**",".codex/**"]} -->

1. Confirm the distribution and import are both exactly `FigurePanelBuilder`. Set a new version in `python/pyproject.toml` and `python/src/FigurePanelBuilder/__init__.py`. Record changes in the Python section of the changelog. Compare the two LICENSE files.
2. Update [Python examples](docs/Python.md), the [PyPI description](python/README.md), README, project context and relevant wiki links. Run the documentation and ImageJ guide audits. Regenerate the synthetic preview for rendering changes and inspect the output.
   Regenerate both guide formats from `python/src/FigurePanelBuilder/context.py` using the agentify context exporter with `write --root python --package FigurePanelBuilder`, then run `check` with the same arguments. Check the local agentify scaffold for `figurepanelbuilder`, exercise both local runners, verify the installed command outside the checkout and keep all private instructions out of distribution archives.
3. From `python/` run `python -m pytest -q tests`, `python -m build` and `python -m twine check --strict dist/*`. Inspect the wheel and source archive for unintended files and secrets. Install the wheel outside the source tree and exercise the demo and exports. Keep build products out of Git. Test both desktop entry points offscreen, navigate the five steps and compare exported pixels to scripted rendering. Check the populated interface at two widths and refresh the [desktop guide](docs/Desktop.md) for visible changes.
4. Push the reviewed revision to main. Run the manual [Publish Python package](.github/workflows/publish-python.yml) workflow on main with the exact Python version. The PyPI trusted publisher is Jay2owe/FigurePanelBuilder, workflow publish-python.yml, environment pypi. Only the publishing job gets OpenID Connect permission. Never store a token in this repository.
5. Confirm the wheel and source archive at https://pypi.org/project/FigurePanelBuilder/ and the workflow commit. Install the exact published version in a clean environment. Confirm package metadata, case-sensitive import, six demo images, 12 measurement rows, two representative rows in the grid and readable exports. Record the published file hashes and run URL. Never replace an existing PyPI version.

## Fiji identity and artifact

- Read the version from `pom.xml` at deployment time; `CITATION.cff`, the
  README install line and `CHANGELOG.md` must name the same version.
- Record the exact source commit and the selected jar SHA-256.
- Select exactly one `target/FigurePanelBuilder-*.jar`; exclude sources, tests,
  `original-*`, and non-plugin jars.

## Channels, in publication order

1. `local-fiji`: the maintainer's working Fiji `plugins` folder. Remove only
   `^FigurePanelBuilder-.*\.jar$`; verify exactly one live jar with a matching
   SHA-256, then restart Fiji.
2. `github-release`: annotated tag `vX.Y.Z` on the release commit and a GitHub
   release with `FigurePanelBuilder-X.Y.Z.jar` attached. Verify the asset hash.
3. `zenodo`: archived automatically from the GitHub release. Cite the version
   DOI in `CITATION.cff` and the README afterwards; the README badge keeps the
   concept DOI `10.5281/zenodo.21933265`. Before tagging, drop the previous
   version's DOI from `CITATION.cff` so the archive does not cite another version.
4. `imagej-update-site`: `FigurePanelBuilder` at
   `https://sites.imagej.net/FigurePanelBuilder/`, published only through
   `.github/workflows/fiji-update-site-upload.yml`. Point its `ARTIFACT_GLOB`,
   `RELEASE_ASSET_URL` and `RELEASE_ASSET_SHA256` at the GitHub release asset,
   run it with `dry_run=true`, then live with `confirm_live_upload`.
   Verify the site's `db.xml.gz` lists the new jar and checksum.

No shared lab distribution folder is declared. Do not invent one.

## Gates

- `mvnw clean package` with all tests passing on the release commit.
- One Fiji check that runs Figure Panel Builder on a small input inside Fiji.
- Update-site dry run passes before the live upload.

## Secrets

- Update-site credentials are workflow secrets and must never be stored here.
