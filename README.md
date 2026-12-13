# Flitz

Flitz is a small Python-like ahead-of-time compiler. It translates a supported subset of terminal programs to C++ and builds native executables. Programs that use dynamic Python features run through Python 3. UI files are packaged as macOS apps with a native window and a WebKit-based interface.

## Project layout

- `src/flitz.py`: compiler implementation
- `flitz`: command-line launcher
- `examples/terminal`: arithmetic, lists, and functions
- `examples/extensions`: file, math, and system examples
- `examples/ui`: windows and a Canvas game demo
- `build/programs`: compiled terminal programs
- `build/apps`: macOS app bundles and generated Swift files
- `docs/Flitz-Dokumentation.html`: full language guide

## Requirements

- Python 3 to run the compiler and dynamic programs
- Clang++ to build native terminal programs
- macOS and Swift (`swiftc`, usually provided by the Xcode Command Line Tools) to build UI apps

Check your tools from Terminal:

```sh
python3 --version
clang++ --version
swiftc --version
```

## Build and run

From the project directory:

```sh
./flitz examples/terminal/listen_funktionen.flz -O --run
```

Use `/use ui` at the beginning of a file to build a macOS app. `--run` opens it after building:

```sh
./flitz examples/ui/flappy_game.flz --run
```

Other useful options:

```sh
./flitz program.flz                 # build only
./flitz program.flz --run            # build and run
./flitz program.flz -O --run         # enable native C++ optimization
./flitz program.flz -o output_name   # choose the output path
./flitz program.flz --emit-c code.cpp # write generated C++ source
```

Builds are placed in `build/programs` or `build/apps` by default. Dynamic programs also produce a Python file and a small shell launcher. Python 3 must be available when that launcher runs. `-O` affects the native C++ build; it does not optimize the Python runtime.

## Supported terminal language

The native compiler supports a limited set of numeric programs:

- Numbers, variables, arithmetic, comparisons, `if`/`else`, `for`, and `range`
- Simple functions with positional integer arguments and integer return values
- Integer lists with literals, indexing, assignment, `.append()`, `len()`, `sum()`, and `print()`
- Dictionaries with text keys and integer values, including literals, indexing, assignment, `len()`, and `print()`
- Common built-ins: `print`, `range`, `abs`, `min`, `max`, `len`, and `sum`
- `/use math`: `math.pi`, `sqrt`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `log`, `log10`, `exp`, `floor`, `ceil`, `fabs`, and `pow`
- `/use fileh`: `fileh.open(path, "r"|"w"|"a")`, then file `.read()`, `.write(text)`, and `.close()`
- `/use sys`: `sys.run(command)` and `sys.exit(code)`

Many Python features, including floats, strings, booleans, mixed-value lists and dictionaries, keyword arguments, and functions with values of any type, use the dynamic Python 3 runtime instead of the native compiler.

Example:

```python
def square(x):
    return x * x

values = [1, 2, 3]
values.append(square(4))
print(sum(values))

points = {"x": 3, "y": 7}
points["x"] = square(5)
print(points["x"])
```

## Extensions

Put extension directives at the very top of the `.flz` file, one per line. Available extensions are `/use ui`, `/use math`, `/use fileh`, and `/use sys`.

- `/use math` enables math functions and constants.
- `/use fileh` provides text file operations and simple JSON string/number helpers. For general JSON parsing, use Python's `json` module in dynamic programs.
- `/use sys` provides `sys.run()` for shell commands and `sys.exit()` to end the program. Shell commands run with the current user's permissions.
- `/use ui` enables windows, widgets, Canvas, images, sound, and the small game API.

## UI and games

The UI API is described in detail in [`docs/Flitz-Dokumentation.html`](docs/Flitz-Dokumentation.html). A minimal window can be written like this:

```python
/use ui
window = fz.window("My first app", width=520, height=360)
title = fz.label("Welcome to Flitz!")
field = fz.input("Your name")
button = fz.button("Greet")
button.on("click", "title.set_text('Hello, ' + field.value())")
window.init()
```

For games, create the game first, then create each shape or sprite in a variable. Call `.init()` to show a game object and `.del()` to remove it. Register functions with `game.on(...)`. The game API provides a frame loop, keyboard and mouse events, sprites, rectangle-based collision checks, and 2D drawing. It is a small Canvas API, not a full game engine. The Flappy-style example is in `examples/ui/flappy_game.flz`.

## VS Code extension

The `vscode-extension/` directory contains syntax highlighting, snippets, and commands for compiling and running `.flz` files. Open the Flitz project folder in VS Code. The extension searches for `src/flitz.py` or the `flitz` launcher; alternatively, set `flitz.compilerPath`.

Install a packaged VSIX from VS Code using **Extensions → … → Install from VSIX…**, or use:

```sh
code --install-extension PATH_TO_VSIX
```

## Full documentation

Read the [complete Flitz language guide](https://flitz-language.netlify.app/), which covers installation, syntax, runtime modes, extensions, files, UI, events, games, and troubleshooting.
