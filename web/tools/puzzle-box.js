"use strict";

/* Puzzle Box: check the board that was read, then walk the solution.
 *
 * The tool is four screens, one shown at a time (the root's data-screen says
 * which):
 *
 *     upload    where it starts
 *     crop      picking the puzzle out of a screenshot
 *     verify    correcting the board before it is solved: tap two tiles or
 *               drag one onto another to swap them. Cancel goes back where
 *               verify came from. After a reading, Retry opens the file
 *               picker and Crop goes back to crop, the square on the part
 *               that was read
 *     solution  one move at a time on the puzzle's own artwork; tapping the
 *               tile to move is the same as Next. Autoplay presses Next by
 *               itself at the speed slider's pace (PuzzleBoxModel.autoplay).
 *               Modify Board goes back one step, to verify as it was when
 *               Solve was pressed
 *
 * showVerify() is the way into verify, whether the board was entered by hand,
 * read from a picture, or brought back by Modify Board.
 *
 * A screenshot is checked, shrunk and re-encoded here before it is sent to be
 * read (PuzzleBoxModel.uploadSize). It is held only in `shot`, a variable of
 * this page: never in storage, never on disk. It is let go as soon as it is no
 * longer needed -- a new upload, Retry, Cancel back to the start, a board
 * entered by hand, leaving the page. It outlives a solution, because Modify
 * Board goes back to verify with What we saw beside the board.
 *
 * All the board logic is web/tools/puzzle-box-model.js (window.PuzzleBoxModel);
 * this file only draws. The solution is worked out once, and stepping through
 * it asks the solver nothing.
 */

(function () {
  const SIZE = 5;
  const CELLS = SIZE * SIZE;
  const PICKER_PX = 46;          // a tile at the sprite's own size
  const DRAG_PX = 6;             // a press that travels less than this is a tap
  const LIFT = 1.1;              // how much a dragged tile grows
  const CLICK_GUARD_MS = 500;    // how long a handled press waits for its click
  const SAW_PX = 480;            // the "what we saw" canvas, in its own pixels
  const CROP_VIEW = 0.6;         // the crop picture's most height, of the window's
  const UPLOAD_ERRORS = {
    bytes: "{{pb_err_file_too_big}}",
    pixels: "{{pb_err_too_many_pixels}}",
    damaged: "{{pb_err_damaged}}",
  };
  const FORMAT_ERROR = "{{pb_err_format}}";
  // What askingFirst asks: before a fresh start, and before a new file chosen
  // on verify (Retry, or Upload Image on a board entered by hand).
  const START_OVER_WORDS = Object.freeze({
    title: "{{pb_start_over_title}}",
    message: "{{pb_start_over_message}}",
    confirm: "{{pb_start_over_confirm}}",
  });
  const RETRY_WORDS = Object.freeze({
    title: "{{pb_retry_confirm_title}}",
    message: "{{pb_retry_confirm_message}}",
    confirm: "{{pb_retry_confirm}}",
  });
  // The messages prepareShot() refuses with: the only ones shown as they are.
  const SHOWN_UPLOAD_ERRORS = [...Object.values(UPLOAD_ERRORS), FORMAT_ERROR];
  const SVG_NS = "http://www.w3.org/2000/svg";
  const ARROWS = { up: "↑", down: "↓", left: "←", right: "→" };
  const DIRECTION_NAMES = {
    up: "{{pb_dir_up}}",
    down: "{{pb_dir_down}}",
    left: "{{pb_dir_left}}",
    right: "{{pb_dir_right}}",
  };
  // The names of PuzzleBoxModel.AUTOPLAY_STOPS, under the speed slider.
  const SPEED_NAMES = {
    slow: "{{pb_speed_slow}}",
    medium: "{{pb_speed_medium}}",
    fast: "{{pb_speed_fast}}",
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function button(className, text, onClick) {
    const node = el("button", className, text);
    node.type = "button";
    if (onClick) node.addEventListener("click", onClick);
    return node;
  }

  const tileName = (tile) => (tile
    ? "{{pb_tile_label}}".replace("{n}", tile)
    : "{{pb_empty_space}}");

  const failed = (message) => new Error(message);

  // --- getting a screenshot ready to send ------------------------------------

  /* `file` as a loaded <img>, from an object URL that `done()` revokes. The
     browser reads the size from the file's header here; the pixels are not
     decoded until the picture is drawn. */
  function loadImage(file) {
    const url = URL.createObjectURL(file);
    const img = new Image();
    const done = () => {
      img.removeAttribute("src");
      URL.revokeObjectURL(url);
    };
    return new Promise((resolve, reject) => {
      img.onload = () => resolve({ img, done });
      img.onerror = () => {
        done();
        reject(failed(UPLOAD_ERRORS.damaged));
      };
      img.src = url;
    });
  }

  /* The picture upright (EXIF), shrunk to PuzzleBoxModel.uploadSize, on a
     canvas. The file is decoded by createImageBitmap; a browser that refuses
     its options draws the loaded <img> instead, which browsers also turn
     upright. */
  async function shrink(file, img) {
    let source = img;
    let bitmap = null;
    if (typeof createImageBitmap === "function") {
      try {
        bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
        source = bitmap;
      } catch {
        bitmap = null;
      }
    }
    try {
      const width = bitmap ? bitmap.width : img.naturalWidth;
      const height = bitmap ? bitmap.height : img.naturalHeight;
      const size = window.PuzzleBoxModel.uploadSize(width, height);
      const canvas = document.createElement("canvas");
      canvas.width = size.width;
      canvas.height = size.height;
      const context = canvas.getContext("2d");
      context.imageSmoothingQuality = "high";
      context.drawImage(source, 0, 0, size.width, size.height);
      return canvas;
    } catch {
      throw failed(UPLOAD_ERRORS.damaged);
    } finally {
      if (bitmap) bitmap.close();
    }
  }

  function encode(canvas) {
    const { type, quality } = window.PuzzleBoxModel.UPLOAD;
    return new Promise((resolve, reject) => canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(failed(UPLOAD_ERRORS.damaged))),
      type, quality));
  }

  function dataUrl(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(failed(UPLOAD_ERRORS.damaged));
      reader.readAsDataURL(blob);
    });
  }

  /* `file` checked, shrunk and encoded: { canvas, width, height, dataURL,
     url } where `url` is an object URL of the JPEG for showing it. Refuses with
     the message to show. Nothing about it is kept anywhere but the answer. */
  async function prepareShot(file) {
    const Model = window.PuzzleBoxModel;
    let problem = Model.uploadProblem({ bytes: file.size });
    if (problem) throw failed(UPLOAD_ERRORS[problem]);
    const head = new Uint8Array(await file.slice(0, 16).arrayBuffer());
    if (!Model.imageKind(head)) throw failed(FORMAT_ERROR);

    const { img, done } = await loadImage(file);
    let canvas;
    try {
      problem = Model.uploadProblem({
        bytes: file.size, width: img.naturalWidth, height: img.naturalHeight });
      if (problem) throw failed(UPLOAD_ERRORS[problem]);
      canvas = await shrink(file, img);
    } finally {
      done();
    }
    try {
      const blob = await encode(canvas);
      return {
        canvas,
        width: canvas.width,
        height: canvas.height,
        dataURL: await dataUrl(blob),
        url: URL.createObjectURL(blob),
      };
    } catch (exc) {
      canvas.width = canvas.height = 0;
      throw exc;
    }
  }

  function releaseShotData(held) {
    URL.revokeObjectURL(held.url);
    held.canvas.width = held.canvas.height = 0;   // frees its pixels now
    held.dataURL = null;
  }

  registerTool("puzzle-box", {
    mount(page, tool) {
      // The model's script sorts before this one, so it has run by now.
      const Model = window.PuzzleBoxModel;

      let board = Model.SOLVED.slice();   // the board on the verify screen
      let puzzle = Model.PUZZLES[0].id;
      let uncertain = new Set();          // positions the reading was unsure of
      let selected = null;                // position picked for a swap
      let walk = null;                    // cursor through the solution
      let steps = [];
      let walkStart = null;               // verify as it was at Solve (verifyState)
      let modifying = false;              // verify was opened by Modify Board
      let boardSetUp = false;             // verify has been shown since the last fresh start
      let drag = null;                    // the press on a verify tile, if any
      let dropped = false;                // the next pointer click ends a drag
      let droppedTimer = 0;               // when `dropped` stops waiting (guardClick)
      let shot = null;                    // the screenshot (prepareShot), if any
      let crop = null;                    // the crop square, in shot pixels
      let reading = null;                 // what verify shows came from this reading, if any
      let cropDrag = null;                // the press on the crop picture, if any
      let focusOnShow = false;            // the first screen leaves the focus alone
      /* Invalidated whenever what is on screen changes, so an answer from the
         solver or the reader that arrives afterwards is dropped; and busy
         while one is out for what is on screen, which holds the page still. */
      const requests = Model.requests();

      const status = document.getElementById("status");
      const statusHome = status.parentNode;

      const root = el("div", "puzzlebox");
      root.setAttribute("role", "group");
      root.setAttribute("aria-label", tool.title);

      const screens = new Map();
      function screen(name) {
        const section = el("section", "pb-screen pb-" + name);
        section.hidden = true;
        screens.set(name, section);
        root.append(section);
        return section;
      }

      // --- upload ----------------------------------------------------------

      // Also the way out of a reading that is taking too long: it is dropped.
      const enterByHand = () => showVerify(Model.SOLVED.slice(), Model.PUZZLES[0].id, null);

      const uploadCard = el("div", "pb-upload-card");
      // A file input inside its label: the label is the button people see,
      // and on a phone the input opens the photo library.
      const fileInput = el("input", "pb-file");
      fileInput.type = "file";
      fileInput.accept = "image/png,image/jpeg,image/webp";
      fileInput.addEventListener("change", () => {
        const file = fileInput.files && fileInput.files[0];
        fileInput.value = "";   // so choosing the same file again still counts
        if (!file) return;
        if (root.dataset.screen === "upload") {
          takeFile(file);
          return;
        }
        // Chosen through Retry or Upload Image on verify: asked only now, with
        // a file in hand.
        askingFirst(() => retryWith(file), RETRY_WORDS)();
      });
      const uploadBtn = el("label", "primary-btn pb-upload-btn");
      uploadBtn.append(fileInput, el("span", "", "{{pb_upload}}"));

      const preview = el("img", "pb-preview");
      preview.alt = "{{pb_shot_alt}}";
      preview.hidden = true;

      const cropByHandBtn = button("secondary-btn pb-crop-hand", "{{pb_crop_by_hand}}",
        () => showCrop());
      cropByHandBtn.hidden = true;
      const uploadActions = el("div", "toolactions");
      uploadActions.append(uploadBtn, cropByHandBtn,
        button("secondary-btn pb-enter", "{{pb_enter_hand}}", enterByHand));
      uploadCard.append(el("p", "dict pagehint", "{{pb_upload_hint}}"), preview, uploadActions);
      screen("upload").append(uploadCard, el("div", "pb-status-slot"));

      // A screenshot dropped anywhere on the card.
      const carriesFiles = (event) => Boolean(event.dataTransfer)
        && Array.from(event.dataTransfer.types || []).includes("Files");
      uploadCard.addEventListener("dragover", (event) => {
        if (!carriesFiles(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = requests.busy ? "none" : "copy";
        uploadCard.classList.add("is-over");
      });
      uploadCard.addEventListener("dragleave", (event) => {
        if (!uploadCard.contains(event.relatedTarget)) uploadCard.classList.remove("is-over");
      });
      uploadCard.addEventListener("drop", (event) => {
        if (!carriesFiles(event)) return;
        event.preventDefault();
        uploadCard.classList.remove("is-over");
        takeFile(event.dataTransfer.files[0]);
      });
      /* A file let go just off the card would otherwise be opened by the
         browser in place of the page. While the upload screen is shown, a drop
         anywhere else is refused instead; the card handles its own first. */
      function refuseStrayDrop(event) {
        if (event.defaultPrevented || root.dataset.screen !== "upload") return;
        if (!carriesFiles(event)) return;
        event.preventDefault();
        if (event.type === "dragover") event.dataTransfer.dropEffect = "none";
      }
      document.addEventListener("dragover", refuseStrayDrop);
      document.addEventListener("drop", refuseStrayDrop);

      // --- crop ------------------------------------------------------------

      const cropFrame = el("div", "pb-crop-frame");
      const cropStage = el("div", "pb-crop-stage");
      const cropImage = el("img", "pb-crop-image");
      cropImage.alt = "{{pb_shot_alt}}";
      cropImage.draggable = false;
      const cropBox = el("div", "pb-crop-box");
      cropBox.tabIndex = 0;
      cropBox.setAttribute("role", "group");
      cropBox.setAttribute("aria-label", "{{pb_crop_label}}");
      const cropHandle = el("span", "pb-crop-handle");
      cropBox.append(cropHandle);
      cropStage.append(cropImage, cropBox);
      cropFrame.append(cropStage);

      const cropReadBtn = button("primary-btn pb-crop-read", "{{pb_crop_read}}",
        () => readShot(crop));
      const cropActions = el("div", "toolactions");
      cropActions.append(
        button("secondary-btn pb-retry", "{{pb_retry}}", askingFirst(startOver)),
        button("secondary-btn pb-enter", "{{pb_enter_hand}}", askingFirst(enterByHand)),
        cropReadBtn);
      screen("crop").append(el("p", "dict pagehint", "{{pb_crop_hint}}"), cropFrame,
        el("div", "pb-status-slot"), cropActions);

      cropStage.addEventListener("pointerdown", pressCrop);
      cropStage.addEventListener("pointermove", moveCropDrag);
      cropStage.addEventListener("pointerup", endCropDrag);
      cropStage.addEventListener("pointercancel", endCropDrag);
      cropStage.addEventListener("lostpointercapture", endCropDrag);
      cropStage.addEventListener("contextmenu", (event) => event.preventDefault());
      cropBox.addEventListener("keydown", keyCrop);

      // --- verify ----------------------------------------------------------

      const types = el("div", "pb-types");
      types.setAttribute("role", "group");
      types.setAttribute("aria-label", "{{pb_puzzle_type}}");
      const typeButtons = Model.PUZZLES.map((entry) => {
        const choice = button("pb-type", undefined, () => {
          if (requests.busy) return;
          // A board entered by hand starts again for the new puzzle; one read
          // from a screenshot is kept (PuzzleBoxModel.boardForType).
          if (entry.id !== puzzle) {
            board = Model.boardForType(board, Boolean(reading));
            if (!reading) {
              selected = null;
              uncertain.clear();
            }
          }
          puzzle = entry.id;
          changed();
        });
        choice.dataset.puzzle = entry.id;
        choice.title = entry.title;
        choice.setAttribute("aria-label", entry.title);
        const picture = el("img");
        picture.src = entry.sprite;
        picture.alt = "";
        choice.append(picture);
        types.append(choice);
        return choice;
      });
      const typeName = el("p", "pb-type-name");

      const verifyBoard = el("div", "pb-board");
      const cells = Array.from({ length: CELLS }, (_, position) => {
        const cell = button("pb-cell");
        cell.addEventListener("click", (event) => {
          // A keyboard click has no detail, and is never the tail of a drag.
          if (event.detail && dropped) dropped = false;
          else if (!drag || !drag.moved) tapCell(position);
        });
        cell.addEventListener("pointerdown", (event) => pressCell(event, position));
        cell.addEventListener("pointermove", dragMove);
        cell.addEventListener("pointerup", dragEnd);
        cell.addEventListener("pointercancel", dragCancel);
        cell.addEventListener("lostpointercapture", dragCancel);
        /* A touch is handled from its pointer events alone (dragEnd), so the
           click a phone makes from it is stopped: phones can drop or delay
           that click (a tap soon after a drag, a quick second tap), and one
           that came late could land on the tile picker. */
        cell.addEventListener("touchend", (event) => {
          if (event.cancelable) event.preventDefault();
        });
        // A long press is the start of a drag here, not a request for a menu.
        cell.addEventListener("contextmenu", (event) => event.preventDefault());
        const art = el("span", "pb-art");
        const badge = el("span", "pb-badge");
        cell.append(art, badge);
        verifyBoard.append(cell);
        return { cell, art, badge };
      });

      // After a reading, the part of the screenshot that was read sits beside
      // the board it was read as.
      const compare = el("div", "pb-compare");
      const saw = el("figure", "pb-saw");
      const sawCanvas = el("canvas", "pb-saw-image");
      sawCanvas.setAttribute("role", "img");
      sawCanvas.setAttribute("aria-label", "{{pb_saw_label}}");
      saw.append(el("figcaption", "", "{{pb_what_we_saw}}"), sawCanvas);
      saw.hidden = true;
      const read = el("figure", "pb-read");
      const readCaption = el("figcaption", "", "{{pb_what_we_read}}");
      readCaption.hidden = true;
      read.append(readCaption, verifyBoard);
      compare.append(saw, read);

      const warnings = el("ul", "pb-warnings");

      /* Two rows: Cancel, then Retry and Crop when the board came from a
         screenshot, or Upload Image when it was entered by hand; under them,
         Solve, as wide as the row above it. */
      const solveBtn = button("primary-btn pb-solve", "{{btn_solve}}", runSolve);
      // After Modify Board, back to the walkthrough where it was, unsolved.
      // Otherwise back to the start, which gives up the board, so it asks.
      const leaveVerify = askingFirst(startOver);
      const verifyCancel = button("secondary-btn pb-cancel", "{{btn_cancel}}", () => {
        if (modifying) returnToWalk(false);
        else leaveVerify();
      });
      /* Another screenshot: straight to the file picker. Nothing is given up
         until a file has been chosen, and then only after asking (the file
         input's change handler); closing the picker changes nothing. Upload
         Image on a board entered by hand does the same. */
      const pickAnotherShot = () => {
        if (!requests.busy) fileInput.click();
      };
      const verifyRetry = button("secondary-btn pb-retry", "{{pb_retry_short}}", pickAnotherShot);
      verifyRetry.setAttribute("aria-label", "{{pb_retry}}");
      // For a reading that worked but found the wrong part of the screenshot:
      // the square starts on the part that was read.
      const verifyCropBtn = button("secondary-btn pb-crop-hand", "{{pb_crop_short}}",
        () => showCrop(reading && reading.crop));
      verifyCropBtn.setAttribute("aria-label", "{{pb_crop_by_hand}}");
      // A board entered by hand: a screenshot after all, read as Retry's is.
      const verifyUpload = button("secondary-btn pb-new", "{{pb_upload}}", pickAnotherShot);
      const verifyOptions = el("div", "pb-verify-options");
      verifyOptions.append(verifyCancel, verifyRetry, verifyCropBtn, verifyUpload);
      const verifyActions = el("div", "pb-verify-actions");
      verifyActions.append(verifyOptions, solveBtn);

      screen("verify").append(
        el("p", "dict pagehint", "{{pb_verify_hint}}"),
        types, typeName, compare, warnings,
        el("div", "pb-status-slot"), verifyActions);

      // --- the tile picker -------------------------------------------------

      const picker = el("dialog", "confirm-dialog pb-picker");
      const pickerTitle = el("h2", "", "{{pb_picker_title}}");
      pickerTitle.id = "pbPickerTitle";
      picker.setAttribute("aria-labelledby", pickerTitle.id);
      const pickerGrid = el("div", "pb-picker-grid");
      const choices = Array.from({ length: CELLS }, (_, i) => {
        const tile = (i + 1) % CELLS;   // 1..24, then the empty space
        const choice = button("pb-cell", undefined, () => pickTile(tile));
        choice.setAttribute("aria-label", tileName(tile));
        const art = el("span", "pb-art");
        const badge = el("span", "pb-badge", tile || "");
        badge.hidden = !tile;
        choice.append(art, badge);
        pickerGrid.append(choice);
        return { tile, choice, art };
      });
      const pickerActions = el("div", "dialog-actions");
      pickerActions.append(button("secondary-btn", "{{btn_cancel}}", () => picker.close()));
      picker.append(pickerTitle, pickerGrid, pickerActions);
      // Fires for Cancel, Escape and a chosen tile alike.
      picker.addEventListener("close", () => {
        const at = selected;
        if (at === null) return;
        selected = null;
        paintVerify();
        cells[at].cell.focus();
      });
      root.append(picker);

      // --- solution --------------------------------------------------------

      const summary = el("p", "pb-summary");
      const count = el("p", "pb-count");
      count.setAttribute("aria-live", "polite");

      const walkBoard = el("div", "pb-board pb-walk");
      walkBoard.setAttribute("role", "group");
      // One element per tile, kept for good, so that a move slides it.
      const tiles = new Map();
      for (let tile = 1; tile < CELLS; tile++) {
        const node = el("div", "pb-tile");
        const art = el("span", "pb-art");
        node.append(art, el("span", "pb-badge", tile));
        // Only the tile to move next answers; paintWalk() says which that is.
        node.addEventListener("click", () => {
          if (node.classList.contains("is-next")) goNext();
        });
        node.addEventListener("keydown", (event) => {
          if (event.key !== "Enter" && event.key !== " ") return;
          if (!node.classList.contains("is-next")) return;
          event.preventDefault();   // Space would scroll the page
          if (!event.repeat) goNext();
        });
        walkBoard.append(node);
        tiles.set(tile, { node, art });
      }

      const arrow = document.createElementNS(SVG_NS, "svg");
      arrow.setAttribute("class", "pb-arrow");
      arrow.setAttribute("viewBox", "0 0 24 24");
      arrow.setAttribute("aria-hidden", "true");
      const arrowPath = document.createElementNS(SVG_NS, "path");
      arrowPath.setAttribute("d", "M12 3 L21 13 H15.5 V21 H8.5 V13 H3 Z");
      arrow.append(arrowPath);

      /* Every move the player asks for stops Autoplay first; stepForward is
         Autoplay's own move, which does not. */
      const prevBtn = button("secondary-btn pb-prev", "{{btn_previous}}", () => {
        autoplay.stop();
        step(() => walk.prev());
      });
      const stepForward = () => step(() => walk.next());
      const goNext = () => {
        autoplay.stop();
        stepForward();
      };
      const nextBtn = button("primary-btn pb-next", "{{btn_next}}", goNext);
      const restartBtn = button("secondary-btn pb-restart", "{{btn_restart}}", restartWalk);
      /* The last move hands the focus to Restart, so Enter held down on that
         move would otherwise run on into Restart as the key repeats. */
      restartBtn.addEventListener("keydown", (event) => {
        if (event.repeat) event.preventDefault();
      });
      /* Likewise when Previous or Next disables itself and hands the focus to
         the other (paintWalk): Enter still held must not press that one too. */
      let handedFocus = null;
      for (const stepper of [prevBtn, nextBtn]) {
        stepper.addEventListener("keydown", (event) => {
          if (event.repeat && handedFocus === stepper) event.preventDefault();
        });
        const settle = () => {
          if (handedFocus === stepper) handedFocus = null;
        };
        stepper.addEventListener("keyup", settle);
        stepper.addEventListener("blur", settle);
      }
      const stepActions = el("div", "toolactions pb-stepping");
      stepActions.append(restartBtn, prevBtn, nextBtn);

      // One step back, to verify as it was at Solve: the board the walk
      // started from, not the one it is at.
      const modifyBtn = button("secondary-btn pb-modify", "{{pb_modify_board}}", modifyBoard);
      modifyBtn.title = "{{pb_modify_board_title}}";
      // Gives up the whole puzzle for the start screen, so it always asks.
      const walkCancel = button("secondary-btn pb-cancel", "{{btn_cancel}}", cancelPuzzle);
      /* Autoplay, beside Modify: disabled while it counts down 3..., 2..., 1...,
         then Stop while it makes the moves by itself. Its labels all sit in
         one grid cell, the hidden ones only sizing it, so the button keeps the
         width of the longest and nothing beside it moves as the label changes. */
      const autoplayBtn = button("primary-btn pb-autoplay", undefined, toggleAutoplay);
      const autoplayLabel = el("span", "pb-autoplay-label", "{{pb_autoplay}}");
      autoplayBtn.append(autoplayLabel);
      // Any digit sizes the countdown: they are all one width (tabular-nums).
      for (const text of ["{{pb_autoplay}}", "{{pb_autoplay_stop}}",
        "{{pb_autoplay_count}}".replace("{n}", "3")]) {
        const sizer = el("span", "pb-autoplay-sizer", text);
        sizer.setAttribute("aria-hidden", "true");
        autoplayBtn.append(sizer);
      }
      /* The countdown hands the focus back to Stop, so Enter held down on
         Autoplay would otherwise run on into Stop as the key repeats. */
      autoplayBtn.addEventListener("keydown", (event) => {
        if (event.repeat) event.preventDefault();
      });
      const editActions = el("div", "toolactions pb-editing");
      editActions.append(walkCancel, modifyBtn, autoplayBtn);

      /* Autoplay's speed: a slider from Slow to Fast with no steps between
         (PuzzleBoxModel.autoplayDelay), never disabled, so it can be set
         before Autoplay is pressed. It keeps its place while the tool is open. */
      const speedBox = el("div", "pb-speed");
      const speed = el("input", "pb-speed-input");
      speed.type = "range";
      speed.min = "0";
      speed.max = "1";
      speed.step = "any";      // continuous; arrow keys move it by a hundredth
      speed.value = String(Model.AUTOPLAY_DEFAULT);
      speed.setAttribute("aria-label", "{{pb_speed_label}}");
      speed.addEventListener("input", () => {
        paintSpeed();
        autoplay.retime();     // the wait under way takes the new speed
      });
      // The names under the stops; aria-valuetext reads the same out.
      const speedMarks = el("div", "pb-speed-marks");
      speedMarks.setAttribute("aria-hidden", "true");
      for (const stop of Model.AUTOPLAY_STOPS) {
        const mark = el("span", "pb-speed-mark", SPEED_NAMES[stop.speed]);
        mark.style.setProperty("--at", String(stop.at));
        speedMarks.append(mark);
      }
      // Says once that the countdown has begun; the button counts visibly.
      const autoplayNews = el("p", "pb-autoplay-news");
      autoplayNews.setAttribute("aria-live", "polite");
      speedBox.append(speed, speedMarks, autoplayNews);

      // A disclosure, closed to begin with, and always the last thing on screen.
      const allMoves = el("details", "pb-all-moves");
      const moves = el("ol", "pb-moves");
      allMoves.append(el("summary", "", "{{pb_show_all}}"), moves);

      screen("solution").append(summary, count, walkBoard, stepActions, editActions,
        speedBox, el("div", "pb-status-slot"), allMoves);

      /* Timers only ever run while the walkthrough is on screen: anything
         else the player does there stops it first, and so does leaving the
         screen, the page going out of sight, or the tool closing. */
      const autoplay = Model.autoplay({
        step: stepForward,
        canStep: () => Boolean(walk && walk.current()) && root.dataset.screen === "solution",
        delay: () => Model.autoplayDelay(Number(speed.value)),
        onChange: paintAutoplay,
        setTimer: (fn, ms) => window.setTimeout(fn, ms),
        clearTimer: (id) => window.clearTimeout(id),
      });
      const stopWhenHidden = () => {
        if (document.hidden) autoplay.stop();
      };
      document.addEventListener("visibilitychange", stopWhenHidden);

      // --- screens ---------------------------------------------------------

      function showScreen(name) {
        const target = screens.get(name);
        /* Hiding the screen that held the focus would drop it to the page's
           <body>, so it moves to the new screen. So does a focus already lost
           that way, when a control was disabled while a request was out. */
        const active = document.activeElement;
        const moveFocus = focusOnShow && (!active || active === document.body
          || (root.contains(active) && !target.contains(active)));
        autoplay.stop();
        requests.invalidate();
        selected = null;
        endDrag();
        dropped = false;
        clearTimeout(droppedTimer);
        cropDrag = null;
        if (picker.open) picker.close();
        for (const [key, section] of screens) section.hidden = key !== name;
        root.dataset.screen = name;
        target.querySelector(".pb-status-slot").append(status);
        flash("");
        paintBusy();
        // After the caller has painted the screen, which decides what can take
        // the focus, and unless it has put the focus somewhere itself.
        if (moveFocus) {
          queueMicrotask(() => {
            if (root.dataset.screen !== name || target.contains(document.activeElement)) return;
            const first = firstControl(target);
            if (first) first.focus({ preventScroll: true });
          });
        }
      }

      // The first control on `section` that can take the focus now.
      function firstControl(section) {
        return Array.from(section.querySelectorAll("button, input, [tabindex]")).find(
          (node) => !node.disabled && node.tabIndex >= 0 && node.getClientRects().length > 0);
      }

      /* `recognition` is null for a board entered by hand, and otherwise
         { uncertain: [positions], warnings: [strings], crop: [x, y, size] }.
         `shown` is for Modify Board only: { uncertain, warnings } as verify
         showed them at Solve, which the corrections made by then may have
         thinned out from the reading's own. It also decides where Cancel goes:
         with it, back to the walkthrough; without, to the start screen. */
      function showVerify(nextBoard, puzzleId, recognition, shown = null) {
        // Nothing more is wanted from a screenshot once a board is entered by hand.
        if (!recognition) releaseShot();
        boardSetUp = true;
        modifying = Boolean(shown);
        reading = recognition;
        board = nextBoard.slice();
        puzzle = Model.PUZZLES.some((entry) => entry.id === puzzleId)
          ? puzzleId : Model.PUZZLES[0].id;
        const marks = shown || recognition || {};
        uncertain = new Set(marks.uncertain || []);
        warnings.replaceChildren(...(marks.warnings || []).map((text) => el("li", "", text)));
        warnings.hidden = !warnings.children.length;
        showScreen("verify");
        paintSaw(recognition && recognition.crop);
        paintVerify();
      }

      // Back to the start, letting go of the screenshot.
      function startOver() {
        releaseShot();
        boardSetUp = false;
        modifying = false;
        walk = null;            // and the walkthrough, if there was one
        walkStart = null;
        steps = [];
        moves.replaceChildren();
        showScreen("upload");
      }

      /* Cancel on the walkthrough: the board, the screenshot and the solution
         all go, back to the start screen. Asked every time, in red. */
      async function cancelPuzzle() {
        autoplay.stop();
        const agreed = await confirmAction({
          title: "{{pb_cancel_puzzle_title}}",
          message: "{{pb_cancel_puzzle_message}}",
          confirm: "{{pb_cancel_puzzle_confirm}}",
          danger: true,
        });
        if (!agreed || !root.isConnected || root.dataset.screen !== "solution") return;
        startOver();
      }

      /* `action`, a fresh start, behind a question when it would throw away a
         board the player set up (PuzzleBoxModel.startOverAsks). No answer
         leaves everything as it was, the screenshot included. A yes goes
         ahead even if a reading or a solve finished while the question was
         open and moved the screen on: starting over drops anything still out.
         Only a tool that has been closed meanwhile does nothing. */
      function askingFirst(action, words = START_OVER_WORDS) {
        return async () => {
          const from = root.dataset.screen;
          if (Model.startOverAsks(from, boardSetUp)) {
            const agreed = await confirmAction({
              ...words,
              danger: true,     // a set-up board is thrown away
            });
            if (!agreed || !root.isConnected) return;
          }
          action();
        };
      }

      /* What verify shows, to come back to with Modify Board: the board, the
         puzzle, the reading (so What we saw and Crop by hand), and the outlines
         and warnings as they stand, after any corrections. */
      function verifyState() {
        return {
          board: board.slice(),
          puzzle,
          reading,
          uncertain: Array.from(uncertain),
          warnings: Array.from(warnings.children, (item) => item.textContent),
        };
      }

      /* Modify Board: back one step, to verify as it was when Solve was
         pressed, to be corrected and solved again. Nothing is lost, so it does
         not ask. */
      function modifyBoard() {
        autoplay.stop();
        if (!walk || !walkStart) return;
        // The screenshot is kept while the walkthrough is open; without it, a
        // reading has nothing to show.
        const recognition = shot ? walkStart.reading : null;
        showVerify(walkStart.board, walkStart.puzzle, recognition, walkStart);
      }

      /* Back from Modify Board to the walkthrough, with no new solve: where it
         was for Cancel, or at the first move (`restart`) for a board solved
         again unchanged, since a Modify Board always goes back to the first
         move. */
      function returnToWalk(restart) {
        if (!walk || !walkStart) return;
        modifying = false;
        puzzle = walkStart.puzzle;   // verify may have changed it, and the art uses it
        if (restart) walk.restart();
        showScreen("solution");
        placeWalk();
        // Cancel puts the focus back on Modify Board, where it came from.
        if (!restart && !screens.get("solution").contains(document.activeElement)) {
          modifyBtn.focus({ preventScroll: true });
        }
      }

      /* Holds the page still while a request is out: no upload, no solve, no
         reading a crop, and (in the handlers) no taps or drags on the board. */
      function paintBusy() {
        const busy = requests.busy;
        root.classList.toggle("is-busy", busy);
        /* On what is being held, never on an ancestor of #status, which sits in
           each screen: aria-busy there would hold back "Reading…" and
           "Solving…" from a screen reader. */
        for (const held of [uploadCard, cropFrame, verifyBoard]) {
          held.setAttribute("aria-busy", String(busy));
        }
        fileInput.disabled = busy;
        cropReadBtn.disabled = busy;
        cropByHandBtn.hidden = !shot || busy;
        const fromShot = Boolean(shot && reading);
        verifyRetry.hidden = !fromShot;
        verifyCropBtn.hidden = !fromShot;
        verifyUpload.hidden = fromShot;
        verifyRetry.disabled = busy;
        verifyCropBtn.disabled = busy;
        verifyUpload.disabled = busy;
        solveBtn.disabled = busy || !Model.problems(board).ok;
      }

      // --- the screenshot ----------------------------------------------------

      /* A file chosen or dropped: checked, shrunk and encoded (prepareShot),
         then read. Refusals are shown on the upload screen. */
      async function takeFile(file) {
        if (!file || requests.busy) return;   // one is already being read
        releaseShot();
        const prepared = await prepareHere(file);
        if (prepared) useShot(prepared);
      }

      /* Retry's file (or Upload Image's), after a yes: the board, screenshot
         and reading on verify stay until the new file has been checked and
         shrunk. One that is
         refused leaves them as they were, with its message in the status
         line; one that is good starts over with it, as a fresh upload. */
      async function retryWith(file) {
        const prepared = await prepareHere(file);
        if (!prepared) return;
        startOver();
        useShot(prepared);
      }

      /* `file` through prepareShot, on whatever screen is showing, which is
         held still meanwhile. The prepared screenshot, or null: refused (the
         message is shown) or no longer wanted (the page moved on). */
      async function prepareHere(file) {
        const mine = requests.begin();
        if (mine === null) return null;  // one is already being read
        paintBusy();
        flash("{{pb_reading}}");

        let prepared = null;
        let problem = null;
        try {
          prepared = await prepareShot(file);
        } catch (exc) {
          // Only this file's own messages are shown; anything else the browser
          // threw is for the console, not the player.
          problem = exc && SHOWN_UPLOAD_ERRORS.includes(exc.message) ? exc.message : null;
          if (!problem) {
            console.error(exc);
            problem = UPLOAD_ERRORS.damaged;
          }
        }
        requests.end(mine);
        if (!requests.isCurrent(mine)) {  // the page moved on meanwhile
          if (prepared) releaseShotData(prepared);
          return null;
        }
        paintBusy();
        if (problem) {
          flash(problem, true);
          return null;
        }
        return prepared;
      }

      // A prepared screenshot becomes the one on hand, and is read.
      function useShot(prepared) {
        shot = prepared;
        preview.src = shot.url;
        preview.hidden = false;
        readShot(null);
      }

      /* Sends the screenshot to be read, the whole of it or (`area`, from the
         crop screen) a square of it in the shrunk picture's pixels. A good
         reading goes on to verify; a failure stays where it was, with Crop by
         hand and Enter board by hand to hand. */
      async function readShot(area) {
        if (!shot) return;
        const mine = requests.begin();
        if (mine === null) return;
        paintBusy();
        flash("{{pb_reading}}");
        const request = { image: shot.dataURL };
        if (area) request.crop = area.slice();

        const data = await solve("puzzle-box-recognize", request);
        requests.end(mine);
        if (!requests.isCurrent(mine) || !shot) return;
        paintBusy();
        if (!data.ok) {
          flash(data.error, true);
          return;
        }
        showVerify(data.board, data.puzzle, {
          uncertain: data.uncertain,
          warnings: data.warnings,
          crop: data.crop,
        });
      }

      function releaseShot() {
        if (!shot) return;
        releaseShotData(shot);
        shot = null;
        crop = null;
        reading = null;
        preview.removeAttribute("src");
        preview.hidden = true;
        cropImage.removeAttribute("src");
        paintSaw(null);
        paintBusy();
      }

      // The part of the screenshot that was read, beside the board.
      function paintSaw(area) {
        const rect = shot && Model.sawRect(area, shot.width, shot.height, SAW_PX);
        saw.hidden = !rect;
        readCaption.hidden = !rect;
        compare.classList.toggle("has-saw", Boolean(rect));
        if (!rect) {
          sawCanvas.width = sawCanvas.height = 0;
          return;
        }
        sawCanvas.width = sawCanvas.height = SAW_PX;
        const context = sawCanvas.getContext("2d");
        context.imageSmoothingQuality = "high";
        context.drawImage(shot.canvas, rect.sx, rect.sy, rect.sw, rect.sh,
          rect.dx, rect.dy, rect.dw, rect.dh);
      }

      // --- cropping by hand --------------------------------------------------

      /* `area` is where the square starts: the part a reading read, which can
         overhang the picture and is not in whole pixels, so it is fitted to
         the picture first. Without one it starts centred. */
      function showCrop(area) {
        if (!shot || requests.busy) return;
        crop = Model.fitCrop(area, shot.width, shot.height);
        cropImage.src = shot.url;
        showScreen("crop");
        layoutCrop();
        paintCrop();
        cropBox.focus({ preventScroll: true });
      }

      /* The picture as large as fits across the page and in CROP_VIEW of the
         window's height, its own shape. The square is laid over it in percent,
         so only this needs redoing when the page changes size. */
      function layoutCrop() {
        if (!shot) return;
        const across = cropFrame.clientWidth;
        if (!across) return;
        const tall = Math.max(200, window.innerHeight * CROP_VIEW);
        const width = Math.min(across, (tall * shot.width) / shot.height);
        cropStage.style.width = `${width}px`;
        cropStage.style.height = `${(width * shot.height) / shot.width}px`;
      }

      function paintCrop() {
        if (!shot || !crop) return;
        Object.assign(cropBox.style, Model.cropBoxStyle(crop, shot.width, shot.height));
      }

      /* A press on the square moves it, one on its corner resizes it, and one
         anywhere else on the picture brings the square's centre there first. */
      function pressCrop(event) {
        if (cropDrag || !shot || !crop || requests.busy) return;
        if (!event.isPrimary || event.button !== 0) return;
        event.preventDefault();
        const resize = event.target === cropHandle;
        if (!resize && !cropBox.contains(event.target)) {
          const rect = cropStage.getBoundingClientRect();
          const at = (offset) => Model.toPicture(offset, cropStage.clientWidth, shot.width);
          const [x, y, size] = crop;
          crop = Model.moveCrop(crop,
            at(event.clientX - rect.left) - (x + size / 2),
            at(event.clientY - rect.top) - (y + size / 2),
            shot.width, shot.height);
          paintCrop();
        }
        cropStage.setPointerCapture(event.pointerId);
        cropDrag = {
          pointerId: event.pointerId, resize, start: crop,
          x: event.clientX, y: event.clientY,
        };
        cropBox.focus({ preventScroll: true });
      }

      function moveCropDrag(event) {
        if (!cropDrag || event.pointerId !== cropDrag.pointerId || !shot) return;
        const at = (offset) => Model.toPicture(offset, cropStage.clientWidth, shot.width);
        const dx = at(event.clientX - cropDrag.x);
        const dy = at(event.clientY - cropDrag.y);
        crop = cropDrag.resize
          // The corner follows whichever way the pointer went further.
          ? Model.resizeCrop(cropDrag.start, Math.abs(dx) > Math.abs(dy) ? dx : dy,
            shot.width, shot.height)
          : Model.moveCrop(cropDrag.start, dx, dy, shot.width, shot.height);
        paintCrop();
      }

      function endCropDrag(event) {
        if (!cropDrag || event.pointerId !== cropDrag.pointerId) return;
        const { pointerId } = cropDrag;
        cropDrag = null;
        if (cropStage.hasPointerCapture(pointerId)) cropStage.releasePointerCapture(pointerId);
      }

      // Arrow keys move the square; with Shift, right and down grow it.
      function keyCrop(event) {
        if (!shot || !crop || requests.busy) return;
        if (event.key === "Enter") {
          event.preventDefault();
          if (!event.repeat) readShot(crop);
          return;
        }
        const ways = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
        const way = ways[event.key];
        if (!way) return;
        event.preventDefault();
        const by = Math.max(2, Math.round(Math.min(shot.width, shot.height) / 50));
        crop = event.shiftKey
          ? Model.resizeCrop(crop, (way[0] + way[1]) * by, shot.width, shot.height)
          : Model.moveCrop(crop, way[0] * by, way[1] * by, shot.width, shot.height);
        paintCrop();
      }

      // --- correcting the board --------------------------------------------

      function tapCell(position) {
        if (requests.busy) return;       // the board is being solved
        if (selected === null) {
          selected = position;
          paintVerify();
        } else if (selected === position) {
          openPicker();
        } else {
          swapCells(selected, position);
        }
      }

      // --- dragging a tile -------------------------------------------------

      /* The click a browser may make from a press already handled (a drag, or
         a touch tap) comes straight after it, or not at all. `dropped` waits
         for it only briefly, so that a later click with no press before it,
         from assistive technology, is never taken for one. */
      function guardClick() {
        dropped = true;
        clearTimeout(droppedTimer);
        droppedTimer = setTimeout(() => { dropped = false; }, CLICK_GUARD_MS);
      }

      function pressCell(event, position) {
        if (drag || !event.isPrimary || event.button !== 0 || requests.busy) return;
        dropped = false;
        clearTimeout(droppedTimer);
        const cell = cells[position].cell;
        cell.setPointerCapture(event.pointerId);
        drag = {
          pointerId: event.pointerId, from: position, over: null, moved: false,
          touch: event.pointerType === "touch",
          x: event.clientX, y: event.clientY,
        };
      }

      /* The position under a point, or null off the board. Worked out from the
         board's box, since the dragged tile itself is what is under the pointer. */
      function positionAt(x, y) {
        const rect = verifyBoard.getBoundingClientRect();
        const column = Math.floor(
          (x - rect.left - verifyBoard.clientLeft) / (verifyBoard.clientWidth / SIZE));
        const row = Math.floor(
          (y - rect.top - verifyBoard.clientTop) / (verifyBoard.clientHeight / SIZE));
        const inside = column >= 0 && column < SIZE && row >= 0 && row < SIZE;
        return inside ? row * SIZE + column : null;
      }

      function dragMove(event) {
        if (!drag || event.pointerId !== drag.pointerId) return;
        let dx = event.clientX - drag.x;
        const dy = event.clientY - drag.y;
        const cell = cells[drag.from].cell;
        if (!drag.moved) {
          if (Math.hypot(dx, dy) < DRAG_PX) return;
          drag.moved = true;
          // Where the tile may go sideways without widening the page.
          const rect = cell.getBoundingClientRect();
          const grow = (rect.width * (LIFT - 1)) / 2;
          drag.minX = grow - rect.left;
          drag.maxX = document.documentElement.clientWidth - rect.right - grow;
          cell.classList.add("is-dragged");
        }
        dx = Math.min(drag.maxX, Math.max(drag.minX, dx));
        cell.style.transform = `translate(${dx}px, ${dy}px) scale(${LIFT})`;

        const over = positionAt(event.clientX, event.clientY);
        if (over === drag.over) return;
        if (drag.over !== null) cells[drag.over].cell.classList.remove("is-drop");
        drag.over = over;
        if (over !== null && over !== drag.from) cells[over].cell.classList.add("is-drop");
      }

      function dragEnd(event) {
        if (!drag || event.pointerId !== drag.pointerId) return;
        const { from, moved, touch } = drag;
        const to = positionAt(event.clientX, event.clientY);
        endDrag();
        if (!moved && !touch) return;  // a mouse or pen tap: its click handles it
        guardClick();                  // any click that follows is this press's
        if (!moved) {                  // a touch tap (the touchend listener)
          tapCell(from);
          return;
        }
        // A press that wandered but was let go on its own tile is a tap.
        if (to === from) tapCell(from);
        else if (to !== null) swapCells(from, to);
      }

      function dragCancel(event) {
        if (drag && event.pointerId === drag.pointerId) endDrag();
      }

      // Puts the tile back and forgets the press. Changes nothing on the board.
      function endDrag() {
        if (!drag) return;
        const { pointerId, from, over } = drag;
        drag = null;
        const cell = cells[from].cell;
        cell.classList.remove("is-dragged");
        cell.style.transform = "";
        if (over !== null) cells[over].cell.classList.remove("is-drop");
        if (cell.hasPointerCapture(pointerId)) cell.releasePointerCapture(pointerId);
      }

      function swapCells(from, to) {
        selected = null;
        board = Model.swap(board, from, to);
        uncertain.delete(from);
        uncertain.delete(to);
        changed();
      }

      function openPicker() {
        for (const { tile, choice } of choices) {
          choice.setAttribute("aria-pressed", String(board[selected] === tile));
        }
        picker.showModal();
        paintPicker();
      }

      function pickTile(tile) {
        board = Model.setTile(board, selected, tile);
        uncertain.delete(selected);
        requests.invalidate();
        clearWarnings();
        picker.close();        // its close handler repaints
      }

      function changed() {
        requests.invalidate(); // an answer for the old board is no use
        clearWarnings();
        paintVerify();
      }

      /* The reading's warnings are about the board as it was read, so they go
         at the first change. What is wrong with the board as it now stands is
         in the status line, which paintVerify() keeps up to date; the outline
         on a tile the reading was unsure of goes when that tile is changed. */
      function clearWarnings() {
        warnings.replaceChildren();
        warnings.hidden = true;
      }

      function paintVerify() {
        typeButtons.forEach((choice) => choice.setAttribute("aria-pressed",
          String(choice.dataset.puzzle === puzzle)));
        typeName.textContent = Model.PUZZLES.find((entry) => entry.id === puzzle).title;

        const found = Model.problems(board);
        paintCellArt();
        cells.forEach(({ cell, badge }, position) => {
          const tile = board[position];
          badge.textContent = tile || "";
          badge.hidden = !tile;
          cell.setAttribute("aria-label", "{{pb_cell_label}}"
            .replace("{r}", Math.floor(position / SIZE) + 1)
            .replace("{c}", (position % SIZE) + 1)
            .replace("{tile}", tileName(tile)));
          cell.setAttribute("aria-pressed", String(selected === position));
          cell.classList.toggle("is-uncertain", uncertain.has(position));
          cell.classList.toggle("is-duplicate", found.duplicates.includes(tile));
        });

        solveBtn.disabled = !found.ok || requests.busy;

        // A repeated or absent tile is the cause; "unsolvable" would hide it.
        const list = (numbers) => numbers.map((n) => n || "{{pb_empty_space}}").join(", ");
        const lines = [];
        if (found.duplicates.length) {
          lines.push("{{pb_duplicates}}".replace("{tiles}", list(found.duplicates)));
        }
        if (found.missing.length) {
          lines.push("{{pb_missing}}".replace("{tiles}", list(found.missing)));
        }
        if (!lines.length && !found.solvable) lines.push("{{pb_unsolvable}}");
        flash(lines.join("\n"), lines.length > 0);
      }

      function paintCellArt() {
        const px = verifyBoard.clientWidth / SIZE;
        if (!px) return;         // hidden: the resize observer will be along
        cells.forEach(({ art }, position) =>
          Object.assign(art.style, Model.tileStyle(board[position], puzzle, px)));
      }

      function paintPicker() {
        for (const { tile, art } of choices) {
          Object.assign(art.style, Model.tileStyle(tile, puzzle, PICKER_PX));
        }
      }

      // --- solving ---------------------------------------------------------

      async function runSolve() {
        if (!Model.problems(board).ok) return;
        // Modify Board with nothing changed: the walkthrough already on hand,
        // from the first move, rather than the same solve again. What verify
        // now shows is what a later Modify Board comes back to.
        if (modifying && walkStart
            && Model.sameStart(walkStart.board, walkStart.puzzle, board, puzzle)) {
          if (requests.busy) return;
          walkStart = verifyState();
          returnToWalk(true);
          return;
        }
        const mine = requests.begin();
        if (mine === null) return;       // already solving this board
        const asked = verifyState();     // what Modify Board comes back to
        selected = null;
        paintVerify();
        paintBusy();
        flash("{{pb_solving}}");

        const data = await solve("puzzle-box", { board: asked.board, puzzle: asked.puzzle });
        requests.end(mine);
        if (!requests.isCurrent(mine)) return;    // gone, in the meantime

        paintBusy();
        if (!data.ok) {
          flash(data.error, true);
          return;
        }
        showSolution(data, asked);
      }

      // --- the walkthrough -------------------------------------------------

      /* `asked` is verify as it was at Solve (verifyState). The screenshot, if
         there is one, is kept for Modify Board. */
      function showSolution(data, asked) {
        steps = data.steps;
        walk = Model.walkthrough(steps, asked.board);
        walkStart = asked;
        modifying = false;

        summary.textContent = data.totalMoves === 0 ? "{{pb_already_solved}}"
          : data.totalMoves === 1 ? "{{pb_summary_one}}"
            : "{{pb_summary}}".replace("{n}", data.totalMoves);

        // A new solution starts with the list closed; nothing to list, no list.
        allMoves.open = false;
        allMoves.hidden = !steps.length;
        moves.replaceChildren(...steps.map((move, index) => {
          const item = el("li");
          const jump = button("pb-move",
            `${index + 1}. ${move.tile} ${ARROWS[move.direction]}`,
            () => {
              autoplay.stop();
              step(() => walk.jump(index));
              walkBoard.scrollIntoView({ block: "nearest" });
            });
          jump.setAttribute("aria-label", "{{pb_move_label}}"
            .replace("{n}", index + 1)
            .replace("{tile}", move.tile)
            .replace("{direction}", DIRECTION_NAMES[move.direction]));
          item.append(jump);
          return item;
        }));

        showScreen("solution");
        placeWalk();
      }

      /* Put the tiles in place before transitions are on, or they would all
         slide in from wherever the walk last left them. */
      function placeWalk() {
        walkBoard.classList.add("no-anim");
        paintTileArt();
        paintWalk();
        void walkBoard.offsetWidth;
        walkBoard.classList.remove("no-anim");
      }

      /* Previous, Next (and so the tapped tile) and the move list all come
         through here. A jump to where the walk already is moves nothing. */
      function step(move) {
        const before = walk.index;
        move();
        paintWalk();
        if (walk.index === before) return;
        Sounds.play(Sounds.LIBRARY.puzzleBox.tileMoved);
        if (walk.index === walk.total) Sounds.play(Sounds.LIBRARY.puzzleBox.completed);
      }

      /* Back to the first move, silently, unlike a step. Once 3 or more moves
         have been made it asks first (PuzzleBoxModel.restartAsks); no answer
         changes nothing. */
      async function restartWalk() {
        autoplay.stop();       // before any question is asked
        if (!walk) return;
        if (Model.restartAsks(walk.index)) {
          const asked = walk;
          const agreed = await confirmAction({
            title: "{{pb_restart_title}}",
            message: "{{pb_restart_message}}",
            confirm: "{{pb_restart_confirm}}",
          });
          if (!agreed || !root.isConnected || root.dataset.screen !== "solution"
              || walk !== asked) return;
        }
        walk.restart();
        paintWalk();
      }

      // --- autoplay --------------------------------------------------------

      // Autoplay starts the countdown and Stop stops; during the countdown the
      // button is disabled.
      function toggleAutoplay() {
        if (autoplay.state === "idle") autoplay.start();
        else if (autoplay.state === "playing") autoplay.stop();
      }

      let autoplayRefocus = false;   // the countdown disabled Autoplay while it had the focus

      function paintAutoplay() {
        const { state } = autoplay;
        const hadFocus = document.activeElement === autoplayBtn;
        autoplayLabel.textContent = state === "countdown"
          ? "{{pb_autoplay_count}}".replace("{n}", autoplay.count)
          : state === "playing" ? "{{pb_autoplay_stop}}" : "{{pb_autoplay}}";
        autoplayBtn.disabled = state === "countdown"
          || (state === "idle" && !(walk && walk.current()));
        // Disabled while it counts, but the digit is there to be read.
        autoplayBtn.classList.toggle("is-counting", state === "countdown");
        if (state !== "countdown") autoplayNews.textContent = "";
        else if (!autoplayNews.textContent) {
          autoplayNews.textContent = "{{pb_autoplay_starting}}".replace("{n}", autoplay.countFrom);
        }

        /* A disabled button would drop the focus to the page. Through the
           countdown it comes back to the button once that is Stop, unless the
           player has put it somewhere meanwhile; at the last move, where
           Autoplay stays disabled, it goes to Restart. */
        if (autoplayBtn.disabled) {
          if (hadFocus && state === "countdown") {
            autoplayRefocus = true;
          } else if (hadFocus) {
            const other = [restartBtn, prevBtn].find((node) => !node.disabled);
            if (other) other.focus({ preventScroll: true });
          }
        } else if (autoplayRefocus) {
          autoplayRefocus = false;
          const active = document.activeElement;
          if ((!active || active === document.body || active === autoplayBtn)
              && root.dataset.screen === "solution") {
            autoplayBtn.focus({ preventScroll: true });
          }
        }
      }

      // The slider's fill, and what a screen reader says of its position.
      function paintSpeed() {
        const position = Number(speed.value);
        const seconds = Math.round(Model.autoplayDelay(position) / 100) / 10;
        speed.style.setProperty("--speed", String(position));
        speed.setAttribute("aria-valuetext",
          (seconds === 1 ? "{{pb_speed_valuetext_one}}" : "{{pb_speed_valuetext}}")
            .replace("{speed}", SPEED_NAMES[Model.autoplaySpeed(position)])
            .replace("{s}", seconds));
      }

      function paintTileArt() {
        const px = walkBoard.clientWidth / SIZE;
        if (!px) return;
        for (const [tile, { art }] of tiles) {
          Object.assign(art.style, Model.tileStyle(tile, puzzle, px));
        }
      }

      function paintWalk() {
        const now = walk.board();
        now.forEach((tile, position) => {
          if (!tile) return;
          tiles.get(tile).node.style.transform =
            `translate(${(position % SIZE) * 100}%, ${Math.floor(position / SIZE) * 100}%)`;
        });

        const move = walk.current();
        // A tile that was activated from the keyboard hands the focus on.
        const hadFocus = walkBoard.contains(document.activeElement);
        for (const [tile, { node }] of tiles) {
          const isNext = Boolean(move) && tile === move.tile;
          node.classList.toggle("is-next", isNext);
          if (isNext) {
            node.setAttribute("role", "button");
            node.setAttribute("tabindex", "0");
            node.setAttribute("aria-label",
              "{{pb_next_tile_label}}".replace("{n}", tile));
          } else {
            node.removeAttribute("role");
            node.removeAttribute("tabindex");
            node.removeAttribute("aria-label");
          }
        }
        if (move) {
          arrow.dataset.direction = move.direction;
          tiles.get(move.tile).node.append(arrow);
        } else {
          arrow.remove();
        }

        // A green ring round the board once it is solved; the count line,
        // which is live, already says so in words.
        walkBoard.classList.toggle("is-solved", !move);
        count.textContent = move
          ? "{{pb_move_of}}".replace("{x}", walk.index + 1).replace("{y}", walk.total)
          : "{{pb_solved}}";
        walkBoard.setAttribute("aria-label", move
          ? "{{pb_next_move}}"
            .replace("{tile}", move.tile)
            .replace("{direction}", DIRECTION_NAMES[move.direction])
          : "{{pb_solved}}");

        const pressed = document.activeElement;
        prevBtn.disabled = walk.index === 0;
        restartBtn.disabled = walk.index === 0;
        nextBtn.disabled = !move;
        paintAutoplay();       // disabled at the last move, as Next is
        if (hadFocus) {
          (move ? tiles.get(move.tile).node : restartBtn).focus({ preventScroll: true });
        } else {
          /* Previous at the first move, or Next at the last, has just disabled
             itself, which would drop the focus to the page: it goes to the
             other one. Restart, disabled at the start, hands it to Next. */
          const other = pressed === nextBtn ? prevBtn
            : pressed === prevBtn || pressed === restartBtn ? nextBtn : null;
          if (other && pressed.disabled && !other.disabled) {
            handedFocus = other;
            other.focus({ preventScroll: true });
          }
        }

        Array.from(moves.children).forEach((item, index) => {
          if (index === walk.index) item.firstChild.setAttribute("aria-current", "step");
          else item.firstChild.removeAttribute("aria-current");
        });
      }

      // --- the page --------------------------------------------------------

      page.append(root);
      paintSpeed();
      showScreen("upload");
      focusOnShow = true;      // from here on, a screen change keeps the focus

      /* A tile's picture is sized in pixels, so it is redrawn when a board
         changes size -- including from nothing, when its screen is shown. */
      const resizes = new ResizeObserver(() => {
        paintCellArt();
        if (walk) paintTileArt();
        if (root.dataset.screen === "crop") layoutCrop();
      });
      resizes.observe(verifyBoard);
      resizes.observe(walkBoard);
      resizes.observe(cropFrame);

      return () => {
        autoplay.stop();       // no timer outlives the tool
        document.removeEventListener("visibilitychange", stopWhenHidden);
        document.removeEventListener("dragover", refuseStrayDrop);
        document.removeEventListener("drop", refuseStrayDrop);
        requests.invalidate();
        releaseShot();
        selected = null;       // so the picker's close handler does nothing
        endDrag();
        clearTimeout(droppedTimer);
        resizes.disconnect();
        if (picker.open) picker.close();
        statusHome.append(status);
      };
    },
  });
})();
