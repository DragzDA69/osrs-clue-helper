<div align="center">
  <img src="clues/shared/images/clue_scroll_%28master%29.png" alt="Clue Helper icon" width="84">
  <h1>Clue Helper</h1>
  <p><em>Developed by Dragz</em></p>
  <h3>An all-in-one helper for Old School RuneScape clue scrolls!</h3>

  <p>
    <img src="https://img.shields.io/badge/install-nothing%20to%20install-6ea8fe" alt="Nothing to install">
    <img src="https://img.shields.io/badge/works-offline-6ea8fe" alt="Works offline">
    <img src="https://img.shields.io/badge/desktop-%26%20mobile-6ea8fe" alt="Desktop and mobile">
  </p>

  <p>
    <img src="screenshots/home.png" alt="The tools menu" width="760">
  </p>

  <h3>
    Check out the live web app
    <a href="https://dragzda69.github.io/osrs-clue-helper/">here</a>
  </h3>
</div>

---

### What it is

The fiddly clue steps are easier with something keeping track for you. Each tool is laid out like the interface in the game, so you copy what is on your screen instead of translating it into a grid of boxes first.

Open it on a desktop beside the game, or on your phone while you play.

---

### Tools

| Tool | |
| :-- | :-- |
| **[Light Box](#light-box)** | The 5×5 lights-and-levers puzzle on master clues |
| **[Puzzle Box](#puzzle-box)** | Solve the sliding tile puzzle box, move by move |
| **[Anagram](#anagram)** | Unscramble letters and phrases to find the correct NPC. _Not built yet_ |
| **[Coordinates](#coordinates)** | Find the correct location using the given coordinates. _Not built yet_ |
| **[Cryptic Clue](#cryptic-clue)** | Solve the cryptic clue to find the correct location. _Not built yet_ |
| **[Falo the Bard](#falo-the-bard)** | Find the correct item to bring to Falo the Bard. _Not built yet_ |
| **[Emote Clues](#emote-clues)** | Find the location and gear needed for an emote clue. _Not built yet_ |
| **[Sherlock](#sherlock)** | Complete Sherlock challenge scrolls. _Not built yet_ |
| **[Hot & Cold](#hot--cold)** | Follow the hot and cold clues to find the treasure. _Not built yet_ |
| _More to come_ | _Other clue steps will be added here_ |

---

### Light Box

<img src="screenshots/light-box.png" alt="The Light Box tool, with its answer" width="400">

A light box is a 5×5 grid of lights and eight levers, **A** to **H**, and the goal is to turn every light on. 
The lights a lever changes is different in every box; the helper watches yours and works the answer out from what it sees.

#### How to use it

1. Open the light box in game, and open this tool beside it.
2. Before pulling anything, tap the lights on the helper's box so they match the lights lit in the game, then press **lever A**.
3. Pull lever A in the game.
4. Tap the lights on the helper's box so they match the lights that are lit in the game.
5. Select **lever B** and do the same. The board clears each time — you are
recording how the box looks after each lever, not editing the last one.
6. Work through to **lever H** in order. Levers unlock one at a time, so there no way to lose your place.
7. Press **Solve**.

The answer comes back as a row of levers, as in the picture above. 
Pull each one once in the game, and tap it here to keep your place.

#### Worth knowing

- Pull each lever exactly once as you go, and read the lights carefully. 
One mis-noted light is enough to make a solvable box look unsolvable.
- Move on with very few lights lit and the helper asks whether you are sure —
  that usually means a light was missed.
- Pressing **lever A** takes the starting board exactly as you entered it, and there is no going back from it.
- **Reset** clears the board and starts the box over — including the starting combination.

---

### Puzzle Box

<img src="screenshots/puzzle-box-verify.png" alt="The Puzzle Box tool, checking a board read from a screenshot" width="400"> <img src="screenshots/puzzle-box.png" alt="The Puzzle Box tool, walking through the solution" width="400">

A puzzle box is a 5×5 sliding tile puzzle. The helper reads yours from a screenshot, lets you correct what it read, and then walks you through every move on the puzzle's own artwork.

#### How to use it

1. Take a screenshot with the scrambled puzzle box open. Press **Upload Image**, or drop the picture onto the page. PNG, JPEG and WebP work. With no screenshot, press **Enter board by hand**.
2. If it can't find the puzzle, press **Crop by hand**, drag the square over the puzzle box, frame and all (drag its corner to resize it), and press **Read This Area**.
3. Check the board against your puzzle. Tap two tiles to swap them, or drag one tile onto another. To change a tile's number, tap it, then tap it again and pick from the list. After a screenshot, what was read is shown beside the board, as in the left-hand picture above; **Retry** picks a different screenshot and **Crop** lets you crop this one by hand. On a board entered by hand, **Upload Image** picks a screenshot to read instead, and carries on from there as an upload from the start would. **Cancel** goes back to the start.
4. Make sure the right puzzle type is selected. On a board entered by hand, switching the puzzle type puts the tiles back in order, as **Enter board by hand** starts them; a board read from a screenshot is kept.
5. Press **Solve**.
6. The tile to move next is outlined, with an arrow showing which way it slides, as in the right-hand picture above. Make that move in the game, then press **Next**. Tapping the highlighted tile does the same. **Previous** goes back a move, and **Restart** goes back to the first (once you have made 3 or more moves, it asks first). When the puzzle is solved, a green ring appears round the board. **Cancel**, at the bottom under the speed slider, clears the board, the screenshot and the solution and takes you back to the start; it always asks first.
7. To follow along without pressing **Next** each time, press **Autoplay**, beside **Modify**. It counts down 3..., 2..., 1..., then makes the moves for you one after another, from wherever you are, until the last move. Press **Stop** to pause it where it is. The slider underneath sets the pace, from **Slow** (1.8 seconds between moves) through **Medium** to **Fast** (0.36 seconds), and you can leave it anywhere in between. It starts three quarters of the way to Fast (0.72 seconds). You can set it before you start or change it while it plays. Pressing any other button, tapping the highlighted tile or switching to another browser tab stops Autoplay.

#### Worth knowing

- Check the whole board before you solve it, not only the tiles outlined as unsure. A reading can be wrong.
- Only half of all arrangements can be solved. If yours can't be, two tiles are probably the wrong way round.
- **Show All Moves**, at the bottom, opens a list of the whole solution. Tap a move in the list to jump to it.
- If you find you solved the wrong board, say one tile was misread, press **Modify**. It takes you back one step, to the board as you solved it, with your screenshot and corrections still there. Fix it and press **Solve** to start again from the first move. **Cancel** on that screen returns you to where you were in the solution.
- **Cancel**, **Retry**, **Upload Image** and **Enter board by hand** ask before they clear a board you have set up, with the button that clears it in red. **Retry**, and **Upload Image** on a board entered by hand, ask once you have chosen the new screenshot, so closing the file picker changes nothing, and a file that can't be used leaves your board as it was.
- A solution often runs to a couple of hundred moves. It is not the shortest possible one.
- With sounds enabled, a move makes a sound, and so does finishing the puzzle.
- Your screenshot is not saved anywhere.

---

### Anagram

_Not built yet._ Unscramble letters and phrases to find the correct NPC.

---

### Coordinates

_Not built yet._ Find the correct location using the given coordinates.

---

### Cryptic Clue

_Not built yet._ Solve the cryptic clue to find the correct location.

---

### Falo the Bard

_Not built yet._ Find the correct item to bring to Falo the Bard.

---

### Emote Clues

_Not built yet._ Find the location and gear needed for an emote clue.

---

### Sherlock

_Not built yet._ Complete Sherlock challenge scrolls.

---

### Hot & Cold

_Not built yet._ Follow the hot and cold clues to find the treasure.

---

### Everywhere else

Sound effects are off by default. Turn them on with the **Enable Sounds** switch at the top right of any page, and the setting is remembered.

On a phone, Safari's **Share → Add to Home Screen** gives it an icon that opens fullscreen. The page is a single self-contained file, with its pictures, sounds and solvers inside it. Reopening it from the Home Screen with no signal has not been tested on a device.

---

<div align="center">
  <em>Building or changing the app? See <a href="DEVELOPMENT.md">DEVELOPMENT.md</a>.</em>
</div>
