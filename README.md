# fontsort

Sort a messy fonts folder into family folders, renamed by what each font
actually calls itself.

I download fonts the way everyone does — a pile of `download (3).ttf`
files with no names that mean anything, three copies of the same Inter
Bold, and a couple of files that aren't fonts at all. Every time I
wanted to find a font I had to open it. So I wrote this: point it at
the folder, and it reads the real family and style names out of each
font file's own name table, then files everything away properly.

No dependencies, no fontTools, no install friction. It parses the
TTF/OTF name table itself, in pure Python.

## What it does

```
$ fontsort ~/Downloads/fonts
Sorted ~/Downloads/fonts:
  Moved 4 fonts into 3 families: DejaVu Sans, DejaVu Sans Mono, Liberation Serif.
  1 exact duplicate set aside in Duplicates/.
  Couldn't read 1 file — left in place:
    broken.ttf: file is too short to be a font (11 bytes)
  1 non-font file left untouched.
```

Before:

```
~/Downloads/fonts/
  aaa.ttf            -> DejaVu Sans Bold
  download1.ttf      -> DejaVu Sans
  duplicate-copy.ttf -> DejaVu Sans (same file again)
  qq.ttf             -> Liberation Serif
  xyz.otf            -> DejaVu Sans Mono
  broken.ttf         -> not a font at all
```

After:

```
~/Downloads/fonts/
  DejaVu Sans/
    DejaVu Sans.ttf
    DejaVu Sans-Bold.ttf
  DejaVu Sans Mono/
    DejaVu Sans Mono.otf
  Liberation Serif/
    Liberation Serif.ttf
  Duplicates/
    duplicate-copy.ttf
  broken.ttf           (left alone, reported)
```

Filenames follow the pattern `Family-Style.ext`, with the style left
off for the regular weight. Fonts that call their regular weight
"Book" (DejaVu does) just become `Family.ttf` — "Book Italic" becomes
`Family-Italic.ttf`.

## Install

Python 3.9 or newer. No dependencies.

```bash
pip install git+https://github.com/codewithkrrish/fontsort.git
```

Or clone it and install from source:

```bash
git clone https://github.com/codewithkrrish/fontsort.git
cd fontsort
pip install .
```

## Usage

```bash
fontsort <folder>              # sort the folder
fontsort --scan <folder>       # just list what each font calls itself
fontsort --dry-run <folder>    # show the plan, move nothing
fontsort -r <folder>           # include subfolders
fontsort --flat <folder>       # rename in place, no family folders
fontsort --format json <folder>  # machine-readable report
```

### Options

| Flag | What it does |
| --- | --- |
| `--scan` | List family/style for every font, move nothing |
| `--dry-run` | Print the plan, change nothing |
| `-r, --recursive` | Also sort fonts in subfolders |
| `--flat` | Rename in place instead of grouping by family |
| `--force` | Replace a file that already has the target name (default: keep both, add ` (2)`) |
| `--backup` | With `--force`, keep a `.bak` copy of the file being replaced |
| `--delete-duplicates` | Delete exact duplicates instead of moving them to `Duplicates/` |
| `--quarantine` | Move unreadable files to `_unreadable/` instead of leaving them |
| `--format json` | Report as JSON instead of plain text |
| `-q, --quiet` | Print nothing on success |

Exit codes: `0` done, `1` something wrong with the folder or the files
(a plain one-line message on stderr, never a traceback), `2` bad flags.

### Safety

Nothing is deleted by default. Duplicates go to a `Duplicates/` folder,
unreadable files stay where they are unless you ask for `--quarantine`,
and a filename collision gets a ` (2)` suffix instead of overwriting.
Running it twice is a no-op the second time — already-sorted fonts are
recognised and left alone.

## How it reads font names

TTF, OTF and TTC files all carry a `name` table with the font's own
names in it — family (ID 1), subfamily (ID 2), and the typographic
family/style (IDs 16/17) when the font provides them. fontsort reads
that table directly with `struct`, no font library needed. It prefers
typographic names over legacy ones, prefers English records, and
understands Windows (UTF-16BE) and old Mac (Mac Roman) encodings.

It does not touch the glyph data, so a font with a damaged outline
table still sorts fine as long as its name table is intact.

## Limitations

- A `.ttc` collection is filed under its first font's family and named
  `Family Collection.ttc` — I don't split collections into separate
  files, that would need rewriting the font.
- WOFF and WOFF2 files are not supported (different container, needs a
  decompressor). They are reported as unreadable, not silently skipped.
- Style names come from the font itself, so an oddly-named font gets an
  oddly-named file. That is the font's fault, not mine.
- Name-table parsing is strict about truncated tables: a file cut off
  mid-download is reported as corrupt rather than guessed at.

## Project structure

```
fontsort/
  fontsort/
    __init__.py    version
    __main__.py    `python -m fontsort` entry point
    cli.py         argument parsing, exit codes, output
    fontinfo.py    TTF/OTF/TTC name-table parser (pure stdlib)
    sorter.py      planning, dedupe, moves, reports
  tests/
    conftest.py    builds tiny valid font files by hand
    test_fontinfo.py
    test_sorter.py
    test_cli.py
  pyproject.toml
```

## Tests

```bash
pip install pytest
pytest tests/ -q
```

The suite builds minimal valid TTF files from scratch with `struct`
(no font files checked in) and covers parsing, sorting, duplicates,
collisions, dry runs, quarantine, and CLI exit codes — 40 tests.

## License

MIT — see [LICENSE](LICENSE).

## Author

Krrish — [github.com/codewithkrrish](https://github.com/codewithkrrish)
