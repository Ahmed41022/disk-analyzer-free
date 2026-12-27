# Third-party licenses

Disk Analyzer Free uses the software below. Its own code has the [MIT License](LICENSE).

The packaged app contains the full license texts in its `licenses` folder. **Help → About Disk Analyzer Free → Licenses** opens it. The Python packages contain the texts of the native libraries, and `pip` installs the other packages with their own licenses.

## Desktop app and command line

| Software | License |
| --- | --- |
| [Python](https://www.python.org/) | PSF-2.0 |
| [Qt](https://www.qt.io/), [PySide6 and Shiboken6](https://doc.qt.io/qtforpython-6/) | LGPL-3.0 |
| [Click](https://palletsprojects.com/projects/click/) | BSD-3-Clause |
| [Rich](https://github.com/Textualize/rich) | MIT |
| [markdown-it-py](https://github.com/executablebooks/markdown-it-py), [mdurl](https://github.com/executablebooks/mdurl) | MIT |
| [Pygments](https://pygments.org/) | BSD-2-Clause |
| [platformdirs](https://github.com/tox-dev/platformdirs) | MIT |
| [Send2Trash](https://github.com/arsenetar/send2trash) | BSD-3-Clause |
| [tomli-w](https://github.com/hukkin/tomli-w) | MIT |
| [pypdf](https://github.com/py-pdf/pypdf) | BSD-3-Clause |
| [NumPy](https://numpy.org/) (Python packages only) | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |

## Native code

| Software | License |
| --- | --- |
| [robin-map](https://github.com/Tessil/robin-map) | MIT |
| [nanobind](https://github.com/wjakob/nanobind) | BSD-3-Clause |
| [Zstandard](https://github.com/facebook/zstd) | BSD-3-Clause |
| [xxHash](https://github.com/Cyan4973/xxHash) | BSD-2-Clause |
| [BLAKE3](https://github.com/BLAKE3-team/BLAKE3) | Apache-2.0 or CC0-1.0 |
| [PCRE2](https://github.com/PCRE2Project/pcre2) | BSD-3-Clause WITH PCRE2-exception |
| [Unicode case folding data](LICENSES/Unicode-Data-Files-and-Software-License.txt) | Unicode License V3 |

## Qt and the LGPL

The packaged app uses Qt, PySide6 and Shiboken6 under the GNU Lesser General Public License version 3. They remain separate shared libraries, so you can replace them with your own build. On macOS, replacing them invalidates the app's signature. The notices in the app name the exact versions and link to their source code. Official source archives are at <https://download.qt.io/official_releases/>.
