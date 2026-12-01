"""TETRIS.

Moved out of Activities/activitiesDemo.py unchanged (2026-09-22); every name is
still reachable as activitiesDemo.<name>.
"""

import time

from alttester import By
from vocatooki import ui_actions


# When a board counts as stuck and is restarted (leave TETRIS, open it again):
# the bottom row still blocked this long even while flushing, or one word still
# unbuilt this long (a clean word takes ~20s). At most TETRIS_MAX_RESTARTS times.
TETRIS_STUCK_FLUSH_S = 20.0
TETRIS_STUCK_WORD_S = 90.0
TETRIS_MAX_RESTARTS = 2


def tetris(altdriver):
    """Solves TETRIS: steer falling letter cubes to build the target word.

    Letter cubes (singles like 'e' or duos like 'pi') fall down the centre of a
    grid; Left/Right arrows shift the falling piece one column per tap and the
    Down arrow hard-drops it. The word is complete the moment its letters sit
    contiguously, in order, on the bottom row -- then the board clears and the
    next word loads. Wrong-letter cubes fall too and must be kept away.

    What this activity needed, all found against the live build:

    1. The answer. RTLTMPWordPanel's TMProWordPanel uses TWO data models across
       words: phrase model (Word.word='take a picture' / Text='take a _______',
       same length -- zip the blanks) and word model (Word.word='arrive' while
       Text still shows the PREVIOUS word's stale mask -- the answer is all of
       Word.word). Handling only the first model stalls forever on the second.

    2. The game's tiling. Words arrive split into consecutive PAIRS from the
       left with a final single only for odd lengths ('ta'+'ke', 'of'+'f',
       'pi'+'ct'+'ur'+'e'). Placement must match TILES, not letters: a stray
       single 'k' must be dumped even though 'k' is the next letter of 'take',
       because the real 'ke' duo needs both its columns free. A frontier
       fallback still accepts prefix-continuing pieces if no tile shows up for
       20s, in case a word is ever split differently.

    3. Physical ground truth. The bottom row is re-read every cycle: a correct
       letter at its word column counts as placed however it got there, and a
       placed letter that vanishes means the game RESET the board (dump stacks
       reaching the ceiling do that on long words like 'comfortable') -- the
       tile is then rebuilt when the game cycles it around again.

    4. Closed-loop movement. Arrow taps can be dropped by the game, so after
       tapping the piece's real column is re-read (only within the word/spawn
       corridor -- dump stacks to the right would masquerade as the piece) and
       the shortfall corrected. Dumps go strictly RIGHT of the corridor.

    5. Geometry is live. Grid columns/rows come from the CellPanel cells (the
       grid is sized to the longest word, so nothing is hardcoded), the spawn
       column is the centre, and a reference cell's x acts as a resize sentinel
       to re-derive everything if the window changes.

    NOTE: the app must have OS focus while this runs -- Unity pauses play mode
    when the window is in the background.
    """
    ASM = "Assembly-CSharp"
    RUN_S = 600.0
    REF_CELL = "CellPanel (7)"      # stable named grid cell = resize sentinel
    geo = {"colx": [], "rowy": [], "row_h": ui_actions.scaled(altdriver, 50.0, 708),
           "spawn": 0, "ref_x": None}

    def _bands(vals, tol=None):
        # Columns and rows are told apart by the cells' OWN spacing (under half
        # a pitch), never by a pixel count that fits one window only.
        if tol is None:
            tol = ui_actions.cluster_tolerance(vals, fallback=ui_actions.scaled(altdriver, 25, 708))
        vals = sorted(vals)
        bs = []
        for v in vals:
            if bs and abs(v - bs[-1][-1]) <= tol:
                bs[-1].append(v)
            else:
                bs.append([v])
        return [sum(b) / len(b) for b in bs]

    def capture_geometry():
        xs, ys = [], []
        for e in altdriver.get_all_elements(enabled=True):
            if e.name.startswith("CellPanel"):
                p = e.get_screen_position()
                xs.append(p[0])
                ys.append(p[1])
        if not xs:
            return False
        geo["colx"] = _bands(xs)
        geo["rowy"] = _bands(ys)
        R = len(geo["rowy"])
        geo["row_h"] = ((geo["rowy"][-1] - geo["rowy"][0]) / max(1, R - 1)
                        if R > 1 else ui_actions.scaled(altdriver, 50.0, 708))
        geo["spawn"] = len(geo["colx"]) // 2   # cubes spawn at the centre column
        try:
            geo["ref_x"] = altdriver.find_object(
                By.NAME, REF_CELL).get_screen_position()[0]
        except Exception:
            geo["ref_x"] = None
        return True

    def maybe_recapture():
        if geo["ref_x"] is None:
            return
        try:
            x = altdriver.find_object(By.NAME, REF_CELL).get_screen_position()[0]
            drift = (0.4 * (geo["colx"][1] - geo["colx"][0]) if len(geo["colx"]) > 1
                     else ui_actions.scaled(altdriver, 20, 708))
            if abs(x - geo["ref_x"]) > drift:
                capture_geometry()
        except Exception:
            pass

    def col(x):
        cx = geo["colx"]
        return min(range(len(cx)), key=lambda i: abs(x - cx[i]))

    def row(y):
        ry = geo["rowy"]
        return min(range(len(ry)), key=lambda i: abs(y - ry[i]))

    ctl = {}

    def fetch_controls():
        try:
            ctl["left"] = altdriver.find_object(By.NAME, "LeftArrow")
            ctl["right"] = altdriver.find_object(By.NAME, "RightArrow ")
            ctl["down"] = altdriver.find_object(By.NAME, "DownArrow")
            return True
        except Exception:
            return False

    def progress():
        try:
            a, b = altdriver.find_object(
                By.NAME, "ProgressText").get_text().split("/")
            return int(a), int(b)
        except Exception:
            return 0, 0

    game = {}

    def game_word():
        """The letters the GAME wants built now (TetrisGameManager.wordToLookFor),
        or '' when unreadable. SetNextWord sets it in the same call that spawns
        the new word's first piece -- the panel and the progress counter only
        change after the clear-out animation, by when that first duo had been
        dumped as junk (user, 2026-11-22: "the first duo is always taken right")."""
        for _ in range(2):
            try:
                if "obj" not in game:
                    game["obj"] = altdriver.find_object(By.COMPONENT, "TetrisGameManager")
                word = game["obj"].get_component_property(
                    "com.kideo.learn.english.TetrisGameManager", "wordToLookFor", ASM)
                return str(word or "").strip().lower()
            except Exception:                    # noqa: BLE001 - stale handle / old build
                game.pop("obj", None)
        return ""

    def game_rtl():
        """The game's own reading direction (TetrisGameManager.RTL), read once.

        Direction decides the LAYOUT, not just the text: in an RTL game ScanRow
        reads each row from the LAST column to the first, and SetNextWord
        reverses the letters before cutting them into duo pieces. So the word
        must lie on the board REVERSED in left-to-right column order, and the
        tiles are pairs from the left of that reversed string. LTR: unchanged."""
        if "rtl" not in game:
            value = False
            try:
                obj = game.get("obj") or altdriver.find_object(By.COMPONENT, "TetrisGameManager")
                value = obj.get_component_property(
                    "com.kideo.learn.english.TetrisGameManager", "RTL", ASM)
            except Exception:                    # noqa: BLE001 - not readable: LTR as before
                value = False
            game["rtl"] = value is True or str(value).strip().lower() == "true"
            if game["rtl"]:
                print("[info] tetris: RTL game — the word is laid out reversed, as the game reads it")
        return game["rtl"]

    def read_word():
        """(full, mask) of the current word: the game's own target first (no
        mask needed -- it is the bare letters), else the word panel."""
        word = game_word()
        if word:
            return word, ""
        try:
            wp = altdriver.find_object(By.NAME, "RTLTMPWordPanel")
            full = (wp.get_component_property("TMProWordPanel", "Word.word", ASM) or "")
            mask = (wp.get_component_property("TMProWordPanel", "Text", ASM) or "")
            return full, mask
        except Exception:
            return "", ""

    def target_of(full, mask):
        return "".join(fc for fc, mc in zip(full, mask) if mc == "_").lower()

    def letters_now():
        """Single-letter cubes inside the play area: (letter, x, y)."""
        out = []
        cx, ry, rh = geo["colx"], geo["rowy"], geo["row_h"]
        x_lo, x_hi = cx[0] - rh, cx[-1] + rh
        y_lo, y_hi = ry[0] - rh, ry[-1] + rh
        # The listing carries every object's position for free; only the Texts
        # INSIDE the grid are asked for their text. Reading every Text on the
        # screen first cost 30-40 round trips per read, several reads per piece
        # (01/12/2026: 3-7 minutes for a few words on WebGL).
        for e in altdriver.get_all_elements(enabled=True):
            if e.name == "Text":
                p = e.get_screen_position()
                if not (x_lo <= p[0] <= x_hi and y_lo <= p[1] <= y_hi):
                    continue
                try:
                    t = (e.get_text() or "").strip().lower()
                except Exception:
                    t = ""
                if len(t) == 1 and t.isalpha():
                    out.append((t, p[0], p[1]))
        return out

    def bottom_row_letters():
        """col -> letter resting on the bottom row: the physical ground truth
        of what has been built (also reveals board resets)."""
        out = {}
        for (t, x, y) in letters_now():
            if row(y) == 0:
                out[col(x)] = t
        return out

    def active_piece():
        """The game-controlled falling piece = highest cube(s) AT the spawn
        columns (a single spawns at SPAWN, a duo at SPAWN/SPAWN+1). Capped at
        two cubes so landed neighbours never merge into a bogus piece."""
        sp = geo["spawn"]
        near = [(t, x, y) for (t, x, y) in letters_now() if col(x) in (sp, sp + 1)]
        if not near:
            return None
        top_y = max(y for (_, _, y) in near)
        if row(top_y) < 2:
            return None
        grp = sorted([(t, x) for (t, x, y) in near
                      if abs(y - top_y) < geo["row_h"] * 0.5],
                     key=lambda z: z[1])[:2]
        return ("".join(t for (t, _) in grp),
                col(min(x for (_, x) in grp)), row(top_y))

    def compute_tiles(target):
        """The game's split: consecutive pairs from the left, odd tail single.
        'picture' -> [(0,'pi'),(2,'ct'),(4,'ur'),(6,'e')]."""
        tiles, i = [], 0
        while i < len(target):
            n = 2 if i + 1 < len(target) else 1
            tiles.append((i, target[i:i + n]))
            i += n
        return tiles

    def top_anchor(max_col):
        """Leftmost column of the highest cube(s) within cols 0..max_col --
        restricted to the corridor so dump stacks never look like the piece."""
        letters = [(t, x, y) for (t, x, y) in letters_now() if col(x) <= max_col]
        if not letters:
            return None
        top_y = max(y for (_, _, y) in letters)
        if row(top_y) < 2:
            return None
        xs = [x for (t, x, y) in letters if abs(y - top_y) < geo["row_h"] * 0.5]
        return col(min(xs))

    def move_to(anchor, tc, bound):
        """Closed-loop move: spaced taps toward the target, then re-read the
        piece's real column and correct any dropped tap. Returns column reached."""
        cur = anchor
        for _ in range(8):
            shift = tc - cur
            if shift == 0:
                return cur
            btn = ctl["right"] if shift > 0 else ctl["left"]
            for _ in range(abs(shift)):
                btn.tap()
                time.sleep(0.14)
            time.sleep(0.06)
            a = top_anchor(bound)
            for _ in range(3):                   # one empty read is not "landed"
                if a is not None:
                    break
                time.sleep(0.3)
                a = top_anchor(bound)
            if a is None:
                return cur
            if a == cur:
                # Nothing moved: the game has no live piece yet (its arrow
                # handler returns while currPiece_ is null -- every word set's
                # FIRST piece ignored the taps live). Give it a moment, retry.
                time.sleep(0.4)
            cur = a
        return cur

    def column_tops(skip=()):
        """col -> highest occupied row, ignoring the cells in ``skip`` (the
        falling piece itself)."""
        tops = {}
        for (t, x, y) in letters_now():
            c, r = col(x), row(y)
            if (c, r) not in skip:
                tops[c] = max(tops.get(c, -1), r)
        return tops

    def safe_dump_col(width, filled, anchor, top_row):
        """Where a wrong piece can land without hurting the word, or None.

        Safe columns are those RIGHT of the word, and word columns whose
        letter is already BUILT -- the word is read off the bottom row, so a
        cube stacked above a placed letter changes nothing. Never an unbuilt
        word column, never the spawn pair (a stack there is read as the
        falling piece). Right-of-word first, then the lowest stack.

        Needed for long words (2026-11-22): 'conversation' fills cols 0-11 of a
        13-wide grid, so the old rotation had ONE dump column -- wrong singles
        stacked it to the ceiling and a wrong duo, two wide, stopped at
        cols 11-12 over the word's last cell.
        """
        Wn, Gn, Rn, sp = len(filled), len(geo["colx"]), len(geo["rowy"]), geo["spawn"]
        safe = {c for c in range(Gn) if c >= Wn or filled[c]} - {sp, sp + 1}
        tops = column_tops(skip={(anchor + i, top_row) for i in range(width)})
        best = None
        for c in range(Gn - width + 1):
            span = range(c, c + width)
            if not all(cc in safe for cc in span):
                continue
            heights = {tops.get(cc, -1) for cc in span}
            if len(heights) > 1:
                # Uneven ground: a rigid duo would bridge the lower column and
                # leave a HOLE under it that nothing can ever fill -- the row
                # then never completes, never clears (live: col 7 under an
                # 'am' overhang stalled a flush for good).
                continue
            top = max(heights)
            if top >= Rn - 3:                     # leave headroom under the spawn row
                continue
            key = (0 if c >= Wn else 1, top, -c)
            if best is None or key < best[0]:
                best = (key, c)
        return None if best is None else best[1]

    def piece_at(c0, letters, min_row=2):
        """Do cubes spelling ``letters`` sit at cols c0.. in a FALLING row (>= min_row)?"""
        cells = {}
        for (t, x, y) in letters_now():
            cells[(col(x), row(y))] = t
        for r in range(min_row, len(geo["rowy"])):
            if all(cells.get((c0 + i, r)) == ch for i, ch in enumerate(letters)):
                return True
        return False

    def dump_move(anchor, tc):
        """Open-loop shove of a discarded piece (precision doesn't matter)."""
        shift = tc - anchor
        btn = ctl["right"] if shift > 0 else ctl["left"]
        for _ in range(abs(shift)):
            btn.tap()
            time.sleep(0.1)

    # ---- start early: begin the loop the moment grid+controls+word exist, so
    # the FIRST falling piece is caught high and never lands unsteered --------
    time.sleep(0.5)
    ready = False
    for _ in range(100):                    # up to ~30s for the intro
        if capture_geometry() and fetch_controls():
            full, mask = read_word()
            if target_of(full, mask) or (full and " " not in full.strip()):
                ready = True
                break
        time.sleep(0.3)
    if not ready:
        print("[warn] tetris: play screen never became ready.")
        return
    G = len(geo["colx"])
    R = len(geo["rowy"])
    print("[info] tetris: grid %dx%d, spawn col %d" % (G, R, geo["spawn"]))

    # ---- main solve loop (state persists per word) --------------------------
    t0 = time.time()
    last_log = 0.0
    dump_i = 0
    cur_full = None
    target = ""
    W = 0
    placed = []
    placed_at = []
    tiles = []
    blank_idx = []
    last_place = time.time()
    DUMP_START = G - 1
    # A stall must explain itself: nothing pressed for STALL_S -> print what the
    # solver believes (word, filled, bottom row, piece). Added 2026-11-22 after a
    # 2m42s silent hang on 'conversation'.
    STALL_S = 15.0
    last_act = time.time()
    last_stall = 0.0
    FLUSH_HOLD = 1.5
    flush_since = None
    STUCK_FLUSH_S, STUCK_WORD_S, MAX_RESTARTS = (TETRIS_STUCK_FLUSH_S, TETRIS_STUCK_WORD_S,
                                                 TETRIS_MAX_RESTARTS)
    restarts = 0
    word_since = time.time()
    word_prog = 0                  # the progress counter when the current word began

    def reenter():
        """Leave TETRIS by its back button and open it again from the same
        activity list: a fresh, empty board. True once the grid is playable."""
        from vocatooki import activity_runner, instructions_parrot, scenes  # late: no cycle
        here = scenes._current_scene(altdriver)
        if not activity_runner.back_to_activity_list(altdriver):
            print("[warn] tetris: no way back to the activity list")
            return False
        thumb = activity_runner.find_activity_thumb(altdriver, here or "TETRIS")
        if thumb is not None and ui_actions._press(thumb):
            if here and not scenes.wait_for_scene(altdriver, here, timeout=40):
                print(f"[warn] tetris: {here} did not open again")
                return False
        else:
            # Thumb titles are localised (Arabic on vt354003, 01/12/2026), so the
            # title lookup finds nothing. The runner remembers where the thumb that
            # opened this activity sits: open by position; the scene that opens decides.
            x = activity_runner.CURRENT_THUMB_X
            if x is None or not activity_runner._open_activity_again(altdriver, here or "TETRIS", x):
                print("[warn] tetris: the TETRIS thumb could not be pressed (by title or by position)")
                return False
        instructions_parrot.dismiss_replay_popup(altdriver)
        activity_runner.clear_activity_intro(altdriver, here)
        for _ in range(60):
            if capture_geometry() and fetch_controls():
                return True
            time.sleep(0.3)
        return False

    def stall_report(why):
        nonlocal last_stall
        if time.time() - last_act < STALL_S or time.time() - last_stall < STALL_S:
            return
        last_stall = time.time()
        try:
            board = bottom_row_letters()
            piece_now = active_piece()
        except Exception as e:                       # noqa: BLE001
            board, piece_now = f"unreadable ({e})", None
        print("   [stall] %.0fs idle (%s): word=%r target=%r filled=%s bottom=%s piece=%s prog=%s"
              % (time.time() - last_act, why, cur_full, target,
                 "".join("#" if f else "." for f in (filled if target else [])),
                 board, piece_now, progress()))

    filled = []
    while time.time() - t0 < RUN_S:
        maybe_recapture()
        G = len(geo["colx"])
        full, mask = read_word()
        a, b = progress()
        if b and a >= b:
            print("[info] tetris: all %d words complete." % b)
            return
        if not full:
            time.sleep(0.3)
            continue

        if full != cur_full:
            # two data models (see docstring): phrase+mask zip, or bare word
            if mask and len(full) == len(mask) and "_" in mask:
                blank_idx = [i for i, mc in enumerate(mask) if mc == "_"]
                target = "".join(full[i] for i in blank_idx).lower()
            elif " " not in full.strip():
                blank_idx = []
                target = full.strip().lower()
            else:
                if time.time() - last_log > 2.0:
                    print("   [wait] transition full=%r mask=%r" % (full, mask))
                    last_log = time.time()
                time.sleep(0.15)
                continue
            if game_rtl():
                # Board order = the game's reading order reversed (see game_rtl);
                # blank_idx follows, so mask_fill keeps pointing at the right blank.
                target, blank_idx = target[::-1], blank_idx[::-1]
            cur_full = full
            last_act = time.time()
            flush_since = None
            word_since = time.time()
            word_prog = a
            W = len(target)
            placed = [False] * W
            placed_at = [0.0] * W
            tiles = compute_tiles(target)
            last_place = time.time()
            # dumps go strictly RIGHT of the word columns AND the spawn pair
            DUMP_START = min(G - 1, max(W, geo["spawn"] + 2))
            print("[act] word %r -> build %r tiles=%s (prog %d/%d)"
                  % (full, target, tiles, a, b))
        if not target:
            time.sleep(0.3)
            continue

        # physical ground truth: reconcile with the bottom row (see docstring)
        onboard = bottom_row_letters()
        now_t = time.time()
        for j in range(W):
            if onboard.get(j) == target[j]:
                placed[j] = True
                placed_at[j] = now_t
            elif placed[j] and now_t - placed_at[j] > 3.0:
                print("   [reset] pos%d %r vanished; will rebuild" % (j, target[j]))
                placed[j] = False
        mask_fill = [(j < len(blank_idx) and blank_idx[j] < len(mask)
                      and mask[blank_idx[j]] != "_") for j in range(W)]
        filled = [placed[j] or mask_fill[j] for j in range(W)]
        # What the BOARD really holds (2026-11-22). ``filled`` is optimistic -- a
        # tile counts the moment it is dropped -- and dumping onto such a column
        # put junk under a letter that never landed. Only ``verified`` columns
        # are safe to stack on.
        verified = [onboard.get(j) == target[j] or mask_fill[j] for j in range(W)]
        # The game only clears a row when it is FULL (TetrisGameManager.ScanRow),
        # and a rigid duo cannot reach row 0 over an occupied cell. So a WRONG
        # letter in a word column, or a tile half-covered by another piece (live:
        # 'nv' dumped at cols 11-12 left 'n' in col 11 and the 'on' tile could
        # never land -- 600s at 0/4 on 'conversation'), blocks the word for good.
        # Way out: fill the bottom row's empty cells until the game clears it.
        junk = [j for j in range(W) if j in onboard and onboard[j] != target[j]
                and not mask_fill[j]]
        blocked = [lt for (s, lt) in tiles
                   if not all(verified[c] for c in range(s, s + len(lt)))
                   and any(c in onboard for c in range(s, s + len(lt)))
                   and any(c not in onboard for c in range(s, s + len(lt)))]
        # Only a block that HOLDS counts: a finished word's clear-out animation
        # empties the row a cell at a time and looks blocked for an instant.
        if junk or blocked:
            flush_since = flush_since or time.time()
        else:
            flush_since = None
        flush = bool(flush_since and time.time() - flush_since >= FLUSH_HOLD)
        if flush and time.time() - last_log > 5.0:
            print("   [flush] bottom row blocks the word (junk at %s, blocked tiles %s): "
                  "filling its gaps so the game clears it" % (junk, blocked))
            last_log = time.time()

        # A board that will not come right is restarted, not fought (user,
        # 2026-11-22: "if it gets stuck, go back and re-enter for fast solving").
        # A fresh board takes about a minute; a jammed one can eat the budget.
        stuck = ""
        if flush_since and time.time() - flush_since >= STUCK_FLUSH_S:
            stuck = "bottom row blocked for %.0fs" % (time.time() - flush_since)
        elif time.time() - word_since >= STUCK_WORD_S:
            stuck = "%r not built after %.0fs" % (target, time.time() - word_since)
        if stuck and restarts < MAX_RESTARTS:
            restarts += 1
            print("   [restart] board stuck (%s) — leaving TETRIS and re-entering for a "
                  "fresh board (%d/%d)" % (stuck, restarts, MAX_RESTARTS))
            if not reenter():
                # Returning quietly here read as PASSED upstream (01/12/2026, vt354003
                # lesson 2: 45 s, nothing finished). The board was NOT played to the
                # end, so say so loudly; the runner retries or fails with this reason.
                raise RuntimeError(f"TETRIS board stuck ({stuck}) and the activity could not be "
                                   f"re-entered for a fresh board")
            cur_full, target, W, tiles, blank_idx = None, "", 0, [], []
            placed, placed_at, filled = [], [], []
            flush_since, word_since, last_act = None, time.time(), time.time()
            G = len(geo["colx"])
            continue
        if all(filled) and not flush:
            stall_report("word built, waiting for the game to advance")
            time.sleep(0.4)
            continue                       # built; wait for the game to advance

        piece = active_piece()
        if piece is None:
            stall_report("no falling piece at the spawn columns")
            time.sleep(0.12)
            continue
        pl, anchor, tr = piece
        tdone = [all(filled[c] for c in range(s, s + len(lt)))
                 for (s, lt) in tiles]
        hit = next((idx for idx, (s, lt) in enumerate(tiles)
                    if lt == pl and not tdone[idx]), None)
        if hit is None:
            # frontier fallback for unexpected tilings (see docstring)
            np_ = next((j for j in range(W) if not filled[j]), W)
            if (time.time() - last_place > 20.0 and np_ < W
                    and np_ + len(pl) <= W and pl == target[np_:np_ + len(pl)]):
                tiles = tiles + [(np_, pl)]
                tdone = tdone + [False]
                hit = len(tiles) - 1
                print("   [fallback] accepting %r at frontier pos%d" % (pl, np_))
        if hit is not None:
            s, lt = tiles[hit]
            # A tile can only land on row 0 when ALL its columns are empty there.
            if any(c in onboard for c in range(s, s + len(lt))):
                hit = None
        if hit is not None:
            s, lt = tiles[hit]
            last_place = time.time()
            reached = move_to(anchor, s, bound=max(W - 1, geo["spawn"] + 1))
            if reached != s:
                # The column read can be stale (live 2026-11-22: 'ex' read as
                # still at col 4 while it already sat at col 0 and completed
                # the word). Look for the piece's own letters before moving it.
                time.sleep(0.25)
                if piece_at(s, pl):
                    reached = s
            # Park only a piece SEEN at the wrong column; one that cannot be
            # found is left alone rather than shoved somewhere on a guess.
            if reached != s and piece_at(reached, pl):
                # Steering fell short: dropping here would put the tile in the
                # wrong word columns as junk. Park it somewhere safe instead.
                park = safe_dump_col(len(pl), verified, reached, tr)
                if park is not None:
                    dump_move(reached, park)
                print("   [miss] %r reached col%d, not %d — parked at col%s"
                      % (pl, reached, s, park))
            ctl["down"].tap()
            if reached == s:
                for i in range(len(lt)):
                    placed[s + i] = True
                    placed_at[s + i] = time.time()
            print("   place %r cols%d..%d reached%d"
                  % (pl, s, s + len(lt) - 1, reached))
        else:
            # Is this really a WRONG piece, or the NEXT word's first piece? The
            # game spawns it a beat before the word panel changes, and it was
            # dumped as junk every time (user, 2026-11-22: "the first duo is
            # always taken to the right" -- 'gu' of 'guess' parked at cols 6-7).
            # So: word built, or panel/progress moved on -> wait for the new word.
            next_full, _next_mask = read_word()
            if (all(verified) or next_full != cur_full
                    or progress()[0] != word_prog):
                if time.time() - word_since < STUCK_WORD_S:
                    time.sleep(0.15)
                    continue
            dump_col = None
            if flush:
                # Into the bottom row's gaps, so it fills up and the game clears it.
                gaps = [c for c in range(G - len(pl) + 1)
                        if all(cc not in onboard for cc in range(c, c + len(pl)))]
                if gaps:
                    dump_col = min(gaps, key=lambda c: abs(c - anchor))
                else:
                    # No gap fits this piece: any LEVEL spot, word columns
                    # included (the row is being flushed anyway), so it never
                    # leaves a hole that would keep the row from filling.
                    tops = column_tops(skip={(anchor + i, tr) for i in range(len(pl))})
                    level = [c for c in range(G - len(pl) + 1)
                             if len({tops.get(cc, -1) for cc in range(c, c + len(pl))}) == 1
                             and tops.get(c, -1) < len(geo["rowy"]) - 3]
                    if level:
                        dump_col = min(level, key=lambda c: (tops.get(c, -1), abs(c - anchor)))
            if dump_col is None:
                dump_col = safe_dump_col(len(pl), verified, anchor, tr)
            if dump_col is None:                 # no safe spot: the old rotation
                dump_col = DUMP_START + (dump_i % max(1, G - DUMP_START))
                dump_i += 1
            dump_move(anchor, dump_col)
            ctl["down"].tap()
            print("   %s %r -> col%d" % ("flush" if flush else "dump", pl, dump_col))
        last_act = time.time()
        time.sleep(0.5)

    a, b = progress()
    print("[warn] tetris: time budget exhausted at %d/%d." % (a, b))
