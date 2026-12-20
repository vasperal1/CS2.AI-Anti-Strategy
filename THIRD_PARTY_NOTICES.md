# Third-party software and asset notices

**Scope:** CS2.AI's private Windows preview, checked December 16, 2026.
This inventory distinguishes code and data shipped with CS2.AI from first-run
downloads, optional installs, and supported inputs. It is not an SBOM or a redistribution
authorization. Preserve and ship complete upstream license/notice files if a
later release actually includes the covered code or binaries.

## Package manifest and optional installs

| Component | Relationship | Verified upstream information |
| --- | --- | --- |
| Windows launcher (Go 1.27.5) | The ZIP ships CS2.AI's compiled Windows x64 launcher and its Go source. The executable incorporates Go runtime/library code; no Go SDK is bundled. | [Go license](launcher/GO-LICENSE.txt), [Go patents](launcher/GO-PATENTS.txt), and [Go component notices](launcher/GO-COMPONENTS.txt). |
| Astral uv 0.13.17 | Not bundled. After first-run consent, the launcher downloads the upstream Windows x64 ZIP and verifies its SHA-256 before using uv. | [Pinned upstream release](https://github.com/astral-sh/uv/releases/tag/0.13.17); [launcher build and runtime details](launcher/BUILD.md). |
| Managed CPython 3.12 x64 | Not bundled. During consented setup, uv selects a managed Python 3.12 build and installs the versions listed in CS2.AI's runtime manifest. The Python patch release and the individual wheels are not locked by file hash in this preview. | [uv managed Python documentation](https://docs.astral.sh/uv/concepts/python-versions/); [Python 3.12 licensing](https://docs.python.org/3.12/license.html). |
| Python standard library / SQLite | Base CLI uses the user's Python installation. No Python or SQLite binaries are bundled. | [Python licensing](https://docs.python.org/3/license.html); [SQLite copyright and licensing](https://www.sqlite.org/copyright.html). Audit the chosen runtime and its bundled components if packaging an installer. |
| setuptools | Build requirement, not an application runtime dependency. | [setuptools license](https://github.com/pypa/setuptools/blob/main/LICENSE). |
| `demoparser2==0.42.2` | Installed on first launch for beta raw demo input; optional in the older CLI. No wheel is bundled. | [PyPI distribution](https://pypi.org/project/demoparser2/0.42.2/), [LaihoE/demoparser MIT text](https://github.com/LaihoE/demoparser/blob/2e83bd2b0308d7e04e45067b476441b2026ad3c4/LICENSE). The repository's copyright line is a template, not a verified attribution name/year. The package metadata has no SPDX license expression. Confirm notice requirements and provenance before vendoring the wheel; do not fill in the template by guess. |
| `zstandard==0.26.0` | Installed on first launch for `.dem.zst` decompression. No wheel is bundled. | [python-zstandard](https://github.com/indygreg/python-zstandard); Windows wheel metadata declares BSD-3-Clause and includes a LICENSE. Still audit the actual native parts before bundling. |
| `awpy==3.7.0` | Optional user install for an independent raw .dem importer. Not bundled. | [Awpy 3.7.0 MIT license](https://github.com/pnxenopoulos/awpy/blob/awpy-python-v3.7.0/LICENSE), copyright (c) 2020–2026 Peter Xenopoulos. Awpy-data's derived game assets are a separate matter, not part of the MIT grant. |

From the published PyPI metadata, demoparser2 depends on pandas, NumPy, Polars,
PyArrow and tqdm; Awpy's core requires Polars and Typer. See `requirements-beta.txt` for the beta’s pinned runtime versions; this notice is not a complete dependency inventory. Audit actual resolved per-platform versions and
bundled native code if distributing a packaged build. For example, [tqdm](https://pypi.org/project/tqdm/)
reports both MPL-2.0 and MIT terms, while numerical wheels can carry their own
bundled-code notices. The hash-verified Windows x64 CPython 3.12 wheels checked
for both optional parsers had no archive paths named LICENSE or NOTICE. This
does not establish that any wheel is safe to repackage without a separate
license review.

## Native desktop preview

The application executable incorporates Go WebView2's COM callback bridge
from [Wails go-webview2 v1.0.23](https://github.com/wailsapp/go-webview2/tree/v1.0.23/pkg/combridge)
and [Go x/sys v0.38.0](https://pkg.go.dev/golang.org/x/sys@v0.38.0/windows).
Their [MIT](launcher/Go-WebView2-Bridge-LICENSE.txt),
[BSD](launcher/Go-xsys-LICENSE.txt), and
[patent notices](launcher/Go-xsys-PATENTS.txt) are included.

The bundled Microsoft x64 WebView2Loader.dll is the vendor-distributed binary
from [Microsoft.Web.WebView2 SDK 1.0.4258.31](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4258.31).
Its application's use is covered by the included [license](launcher/WebView2-LICENSE.txt)
and [notice](launcher/WebView2-NOTICE.txt). The Evergreen WebView2 engine itself
is not bundled or installed by CS2.AI. Microsoft provides and updates the engine
separately. No Microsoft sponsorship or endorsement is implied.

## Input compatibility and research references

| Project | Boundary |
| --- | --- |
| [CS Demo Manager 3.21.1](https://github.com/akiver/cs-demo-manager/blob/v3.21.1/LICENSE) and [CS Demo Analyzer 1.16.1](https://github.com/akiver/cs-demo-analyzer/blob/v1.16.1/LICENSE.md) | MIT code, copyright AkiVer. CS2.AI accepts their JSON exports; neither application is bundled. [demoinfocs-golang](https://github.com/markus-wa/demoinfocs-golang/blob/v5.3.0/LICENSE.md) is MIT, copyright Markus Walther; the Analyzer uses the v4 series. Not a direct CS2.AI dependency. |
| [CS2 Demo Format 5.0.2](https://github.com/Starfie1d1272/cs2-demo-format/blob/v5.0.2/LICENSE) | MIT code, copyright (c) 2026 Xinyu Du. CS2.AI reads supported fields of v3.0/v3.1 exports. No exporter is shipped. If bundling the exporter later, keep its [third-party notices](https://github.com/Starfie1d1272/cs2-demo-format/blob/v5.0.2/THIRD-PARTY-LICENSES.txt) and audit the binary distribution. |
| [CS2 Demo Analysis Kit 0.8.14](https://github.com/Starfie1d1272/cs2-demo-analysis-kit/blob/v0.8.14/LICENSE) | MIT ecosystem packages vs. [AGPL-3.0-only desktop Studio](https://github.com/Starfie1d1272/cs2-demo-analysis-kit/blob/v0.8.14/apps/dak-studio/LICENSE). Neither included. The open-source code licenses do not clear the replay fixtures for CS2.AI's commercial redistribution. Reuse any SDK only at a pinned package boundary; do not copy Studio into a closed-source release. |
| [CS2OpenDev/CS2DemoKit](https://github.com/CS2OpenDev/CS2DemoKit/blob/main/LICENSE) and [CS-NET 5.2.4](https://github.com/Gary2005/cs-net/blob/v5.2.4/LICENSE) | MIT code, research references only. [CS-NET distinguishes Valve game content from its code](https://github.com/Gary2005/cs-net/blob/v5.2.4/README.md); no model weights or game assets are used or cleared here. |
| [Awpy-data](https://github.com/pnxenopoulos/awpy-data#license), [cs2-toolkit](https://github.com/Starfie1d1272/cs2-toolkit/blob/main/ASSETS-NOTICE.md), [Source 2 Viewer](https://github.com/ValveResourceFormat/ValveResourceFormat/blob/master/LICENSE) | Research references / possible local workflows. MIT tooling (cs2-toolkit code: MIT OR Apache-2.0) doesn't license extracted maps, radar images, icons, nav meshes, collision data or callout geometry. None is bundled. |

## Branding and data

Counter-Strike and Counter-Strike 2 are Valve marks. CS2.AI is independent;
no Valve, FACEIT, tournament organizer or team sponsorship is implied.
Match file support is descriptive. The sample interface uses original shapes
and fictional fixtures, not official game art, jerseys, logos or broadcasts.
Some live coordinate projections use numeric parameters derived from game
overview metadata; see [the map-profile table](src/bobby/scout_map_profiles.py)
for provenance. This notice is not clearance to distribute Valve artwork,
other game assets, or third-party recordings.
Operator-provided demos and external research downloads aren't redistributable
merely because CS2.AI can read them. Keep external research files and generated
material containing those files out of the public archive unless cleared.

## Authored minimaps in this candidate

**Minimaps by [setpos.gg](https://setpos.gg).** CS2.AI includes the original, unmodified dark 1024×1024 Dust II, Anubis, Mirage, Ancient and Cache PNG drawings from [setposgg/cs2-minimaps at ec0913a](https://github.com/setposgg/cs2-minimaps/tree/ec0913a39b307b808f425b855e8bcbb0d3e0547c), released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [publisher’s credit guidance](https://github.com/setposgg/cs2-minimaps/blob/ec0913a39b307b808f425b855e8bcbb0d3e0547c/README.md#credit) permits commercial use with that credit. These are authored illustrations, not Valve radar textures, and may lag game changes. CS2.AI uses pinned original bytes as a static illustration of the recognized map. Replay markers are separate and require the exact patch/projection checked against the drawing (Dust II 14199, Anubis 14191, Mirage 14191 and 14201, Ancient 14189 and Cache 14191). The acknowledgment does not clear unrelated game assets or recordings for distribution.
