# Flitz

Flitz ist ein Python-artiger Ahead-of-Time-Compiler. Er übersetzt unterstützte Terminalprogramme in C++ und baut daraus native Programme. UI-Dateien werden als macOS-App mit Fenster gebaut.

## Projektordner

- `src/flitz.py`: Compiler
- `flitz`: Kommandozeilen-Starter
- `examples/terminal`: Rechenbeispiele und Listen/Funktionen
- `examples/extensions`: Datei-, Mathe- und Systembeispiele
- `examples/ui`: Fenster und Canvas-Spiel-Demo
- `build/programs`: kompilierte Terminalprogramme
- `build/apps`: macOS-Apps und erzeugte Swift-Dateien

## Benutzung

Im Projektordner:

```sh
./flitz examples/terminal/listen_funktionen.flz -O --run
```

Mit `/use ui` in der ersten Zeile erzeugt Flitz eine macOS-App. `--run` öffnet sie nach dem Bau:

```sh
./flitz examples/ui/flappy_game.flz --run
```

## Unterstützte Terminalsprache

- Zahlen, Variablen, Rechenoperationen, Vergleiche, `if`/`else`, `for` und `range`
- Eigene Funktionen mit Positionsargumenten und numerischem `return`
- Ganzzahlenlisten: Literale, Index, Zuweisung, `.append()`, `len()`, `sum()` und `print()`
- Wörterbücher mit Textschlüsseln und Ganzzahlwerten: Literale, Index, Zuweisung, `len()` und `print()`
- Häufige eingebaute Funktionen: `print`, `range`, `abs`, `min`, `max`, `len`, `sum`
- `/use math`: `math.pi`, `sqrt`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `log`, `log10`, `exp`, `floor`, `ceil`, `fabs`, `pow`
- `/use fileh`: `fileh.open(path, "r"|"w"|"a")`, Datei `.read()`, `.write(text)`, `.close()`
- `/use sys`: `sys.run(command)` und `sys.exit(code)`

Beispiel für Listen, Dictionaries und Funktionen:

```python
def quadrat(x):
    return x * x

werte = [1, 2, 3]
werte.append(quadrat(4))
print(sum(werte))

punkte = {"x": 3, "y": 7}
punkte["x"] = quadrat(5)
print(punkte["x"])
```

## UI und Spiele

`/use ui` aktiviert Fenster, Widgets, Canvas, Bilder, Sound und die Spiel-API. Spiel-Logik steht in normalen `def`-Funktionen und wird mit `game.on(...)` registriert. `examples/ui/flappy_game.flz` ist das vollständige Flappy-Beispiel.

## Typen, Funktionen und Laufzeit

Listen und Dictionaries mit beliebigen Python-Werten, eigene Funktionen mit Positions- und Schlüsselwortargumenten sowie Rückgaben mit beliebigen Typen funktionieren im dynamischen Modus. Flitz erkennt solche Programme und erstellt ein startbares Programm, das Python 3 verwendet. Dadurch stehen dort auch die Python-Built-ins und Sprachkonstrukte zur Verfügung. Rein numerische Programme im unterstützten Teilbereich werden weiterhin nativ mit C++ kompiliert. Der dynamische Modus ist flexibler, aber nicht schneller als CPython. JSON-Dateien können mit `/use fileh` über `json.loads`-basierte Hilfsfunktionen gelesen werden. `sys.run` führt den angegebenen Shell-Befehl mit den Rechten des aktuellen Benutzers aus. UI-Apps und `swiftc`-Builds benötigen macOS und die Xcode Command Line Tools.

Ein gemischtes Beispiel liegt unter `examples/terminal/dynamic_typen.flz`. Flitz erzeugt für dynamische Programme einen Startbefehl und eine gleichnamige `.py`-Datei im Build-Ordner. Voraussetzung dafür ist Python 3.

## VS Code-Erweiterung

Unter `vscode-extension/` liegt die Flitz-Erweiterung mit Syntaxhervorhebung, Snippets sowie den Befehlen zum Kompilieren und Starten. Das installierbare VSIX-Paket ist `vscode-extension/packages/flitz-language-0.1.0.vsix`. Installiere es in VS Code über **Extensions → … → Install from VSIX…**. Die Erweiterung sucht im geöffneten Flitz-Projekt nach `src/flitz.py` oder `flitz`; alternativ lässt sich `flitz.compilerPath` setzen.

### Spiel-API

Ein Spiel startet mit `game = fz.game(titel, width=..., height=...)`, danach `game.run()`. Registriere normale Flitz-Funktionen als Callbacks:

```python
/use ui
game = fz.game("Spiel", width=420, height=640)
bird = fz.sprite("bird.png", x=90, y=250, width=34, height=26)
bird.init()

def update(dt):
    bird.y += 120 * dt

def draw(dt):
    game.clear()
    game.draw(bird)

game.on("update", update)
game.on("draw", draw)
game.run()
```

`update` erhält `event.dt` in Sekunden; `game.keys` enthält den Zustand der Tasten. Zeichenmethoden sind `game.clear(farbe)`, `game.rect(x,y,breite,höhe,farbe)`, `game.circle(x,y,radius,farbe)`, `game.text(text,x,y,farbe,größe)`, `game.draw(sprite)` und `game.collides(a,b)`. Weitere Spiel-Events sind `keydown`, `keyup` und `click`. Ein vollständiges kleines Beispiel ist `examples/ui/flappy_game.flz`.

Spielobjekte werden in Variablen erstellt. `.init()` zeigt sie im Spiel, `.del()` entfernt sie; ein weiteres `.init()` zeigt sie wieder. Attribute wie `x`, `y`, `width`, `height`, `color` und `value` sind veränderbar. Die Spiel-API bietet eine zentrale Schleife, Tastatur-/Maus-Events, Sprites, Kollisionserkennung und 2D-Zeichnen. Eine separate Physik-Engine, Tilemaps, Partikelsysteme und Gamepad-Unterstützung fehlen noch.
