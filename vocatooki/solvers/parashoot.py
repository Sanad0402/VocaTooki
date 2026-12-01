"""PARASHOOT.

Moved out of Activities/activitiesDemo.py unchanged (2026-09-22); every name is
still reachable as activitiesDemo.<name>.
"""

import math
import time

from alttester import By


def parashoot(altdriver):
    """Solves PARASHOOT: complete each word by shooting the falling letter crates.

    A word shows with blank letters (e.g. "c_t_h"). Crates parachute down, each
    showing a letter on a rotating cube; some crates hold a bird/bomb/fruit
    instead of a letter. The cannon at the bottom pivots left/right and fires a
    laser straight along its barrel. Hitting a needed letter fills a blank;
    hitting a wrong letter -- or a hazard crate -- costs a life. Letting a crate
    fall past is free.

    What this activity needed, all found against the live build:

    1. The answer. `ParashootGameManager.staticChosenWord` is the full word while
       `chosenWord` is the masked version (same idea as the bubbles solver's
       newWord). The missing letters are the blanks: zip the two and take the
       full-word letter wherever the mask has "_". Recomputed after every hit,
       so doubled letters (two blanks needing the same letter) are handled
       naturally -- the letter stays in the set until every blank is filled.

    2. Trust only the VISIBLE letter. The crates are rotating cubes with several
       letter faces, so the letter a crate "has" changes; the only reliable
       reading is the front-face Text on screen right now. Crates are targeted
       by that Text, not by guessing a cube's letter.

    3. Aim by ANGLE, not position. The cannon does not translate -- it pivots
       (left/right buttons rotate its barrel ~+-56 degrees). To hit a crate the
       barrel is rotated to point at the crate, so far-left/right lanes are
       reachable even though the cannon body barely moves. The tilt range is
       measured live at start.

    4. Never fire unless the shot is safe. Only fire when the front-most crate
       along the beam is the target letter and no hazard or wrong-letter crate
       sits on the beam before it -- and only at crates actually on screen
       (screen height from the camera; crates spawn above the top).

    NOTE: the app must have OS focus while this runs -- Unity pauses play mode
    when the window is in the background.
    """
    ASM = "Assembly-CSharp"
    GM = "com.kideo.learn.english.ParashootGameManager"
    RT = "UnityEngine.RectTransform"
    CO = "UnityEngine.CoreModule"

    gm = altdriver.find_object(By.NAME, "ParashootGameManager")

    def prop(f):
        try:
            return gm.get_component_property(GM, f, ASM)
        except Exception:
            return None

    def txt(n):
        try:
            return altdriver.find_object(By.NAME, n).get_text()
        except Exception:
            return None

    def P(n):
        return altdriver.find_object(By.NAME, n).get_screen_position()

    def progress():
        t = txt("ProgressText") or "0/0"
        try:
            a, b = t.split("/")
            return int(a), int(b)
        except Exception:
            return 0, 0

    def lives():
        try:
            return int(txt("LifesNumber"))
        except Exception:
            return -1

    def lost():
        """The game's own 'you lost' popup (lives gone or time up). Up to 01/12/2026
        the solver never looked for it and scanned an empty sky under the popup for
        10+ minutes (vt354003, lesson 3)."""
        try:
            return bool(altdriver.find_objects(By.NAME, "FailureFeedbackPopup(Clone)"))
        except Exception:                            # noqa: BLE001
            return False

    # ---- live geometry (resolution independent) ----
    GUN = P("Gun_1")                       # pivot
    zoneW = P("RightDetector")[0] - P("LeftDetector")[0]
    BOXR = zoneW * 0.42                    # crate half-size
    try:                                   # the live window, never a remembered one
        SCREEN_H = float(altdriver.get_application_screensize()[1])
    except Exception:                      # noqa: BLE001
        SCREEN_H = 824.0
    for cam in ("Main Camera", "Camera"):
        try:
            v = altdriver.find_object(By.NAME, cam).get_component_property(
                "UnityEngine.Camera", "pixelHeight", CO)
            if v:
                SCREEN_H = float(v)
                break
        except Exception:
            pass
    TOP = SCREEN_H * 0.96                  # fully-on-screen ceiling
    ANGLE_TOL = 2.5

    def missing():
        full = (prop("staticChosenWord") or "")
        mask = (prop("chosenWord") or "")
        return set(c2.lower() for c1, c2 in zip(mask, full)
                   if c1 == "_" and c2 != "_")

    def scene():
        """(letters[(letter,x,y)], hazards[(x,y)]) on screen, above the gun.

        Letters are the visible front-face Texts. Hazards are cubes with no
        letter face showing -- bird / bomb / fruit crates.

        One round trip lists everything WITH its position; only the Texts that
        sit in the sky band are then asked for their text. Reading every Text on
        the screen cost 30-40 round trips a pass (01/12/2026: 40 s per letter on
        WebGL), and the crates had moved on by the time a pass ended.
        """
        cubes, letters = [], []
        for e in altdriver.get_all_elements(enabled=True):
            try:
                nm = e.name
                if nm == "Cube (2) 1(Clone)":
                    p = e.get_screen_position()
                    if GUN[1] + BOXR*0.3 < p[1] < TOP:
                        cubes.append((p[0], p[1]))
                elif nm == "Text":
                    p = e.get_screen_position()       # free: the listing carries it
                    if not (GUN[1] < p[1] < TOP):
                        continue
                    t = (e.get_text() or "").strip().lower()
                    if len(t) == 1 and t.isalpha():
                        letters.append((t, p[0], p[1]))
            except Exception:
                continue
        hazards = [(cx, cy) for (cx, cy) in cubes
                   if not any(abs(lx-cx) < BOXR and abs(ly-cy) < BOXR
                              for (_, lx, ly) in letters)]
        return letters, hazards

    # The cannon, its two rotate buttons and the fire button never move: one
    # lookup each, not one per control-loop pass (the press itself still goes
    # through the screen at the object's live position).
    gun_obj = altdriver.find_object(By.NAME, "Gun_1")
    BTN_AT = {name: P(name) for name in ("LeftButton", "RightButton")}
    fire_btn = altdriver.find_object(By.NAME, "FireButton")

    def gun_tilt():
        try:
            e = gun_obj.get_component_property(RT, "localEulerAngles", CO)
            z = e["z"] if isinstance(e, dict) else 0.0
        except Exception:
            z = 0.0
        return z if z <= 180 else z - 360     # signed: + = left, - = right

    def desired_tilt(bx, by):
        return -math.degrees(math.atan2(bx - GUN[0], max(1.0, by - GUN[1])))

    def nudge(err):
        """One proportional rotation step toward the target angle.

        `err` is (desired - current) tilt in degrees; negative means the target
        is to the right (barrel must rotate right). The hold time scales with
        the error so a large gap closes quickly and the last degrees are eased
        in. One step per control-loop pass, so the aim keeps tracking a crate
        that is still swaying and falling rather than committing to a stale spot.
        """
        btn = "RightButton" if err < 0 else "LeftButton"
        # The barrel turns ~85 deg/s while held, so hold for most of the time
        # the gap needs (err/95) -- a big gap is closed in one long hold instead
        # of many short taps -- then ease in near the target, capped so a single
        # hold cannot overshoot wildly.
        dt = min(0.5, max(0.03, abs(err) / 95.0))
        fid = altdriver.begin_touch(BTN_AT[btn])
        time.sleep(dt)
        altdriver.end_touch(fid)

    def path_clear(target, letters, hazards):
        """No hazard / wrong-letter crate lies on the aim ray before the target.

        The laser travels along the barrel toward the target, so a crate whose
        body overlaps that ray at any point closer than the target is hit first.
        The perpendicular threshold is a full crate half-width (plus a margin)
        because it is the crate's *edge*, not its centre, that has to clear the
        beam -- a wrong crate grazing the beam still costs a life.
        """
        Tx, Ty, Tl = target
        gx, gy = GUN
        ux, uy = Tx - gx, Ty - gy
        L = math.hypot(ux, uy) or 1.0
        ux, uy = ux/L, uy/L
        blockers = [(x, y, l) for (l, x, y) in letters] + \
                   [(x, y, None) for (x, y) in hazards]
        for (cx, cy, lab) in blockers:
            if abs(cx-Tx) < 1 and abs(cy-Ty) < 1:
                continue
            vx, vy = cx - gx, cy - gy
            along = vx*ux + vy*uy
            if along <= 0 or along >= L - BOXR*0.3:
                continue                      # behind gun or at/after target
            if abs(vx*uy - vy*ux) < BOXR*1.2 and lab != Tl:
                return False                  # crate overlaps the beam first
        return True

    def fire():
        fire_btn.tap()                         # a screen tap at its live position

    # The cannon rotates freely with no hard stop -- holding a button long
    # enough spins the barrel all the way around, past horizontal and down.
    # That must never happen: it may only aim UP at the falling crates. Every
    # on-screen crate is above the gun, so its aim angle is always within the
    # up hemisphere; MAX_TILT keeps commanded angles there and off the
    # near-horizontal edge where a shot would rake sideways.
    MAX_TILT = 78.0
    print("[info] parashoot: screen_h=%.0f max_tilt=%.0f" % (SCREEN_H, MAX_TILT))

    def reachable(bx, by):
        return abs(desired_tilt(bx, by)) <= MAX_TILT

    def relocate(committed, ms, letters, hazards):
        """Keep tracking the committed crate if it is still a valid shot.

        Returns the crate's fresh position, or None to pick a new one. Staying
        on one crate stops the cannon from swinging between several correct
        letters -- focus on one, and only move to another once this one is shot
        or has fallen past.
        """
        if not committed or committed[0] not in ms:
            return None
        cl, cx, cy = committed
        same = [(l, x, y) for (l, x, y) in letters
                if l == cl and abs(x-cx) < BOXR*1.6 and abs(y-cy) < BOXR*2.2]
        if not same:
            return None                        # shot or fell past -> next crate
        l, x, y = min(same, key=lambda z: (z[1]-cx)**2 + (z[2]-cy)**2)
        if not reachable(x, y):
            return None
        return (l, x, y)

    def pick(ms, letters, hazards):
        """Highest crate whose beam is clear of any wrong / hazard crate.

        Prefer the crate FARTHEST from the cannon (highest on screen): it has the
        longest fall left, giving the most time to aim precisely and land the
        shot rather than rushing a crate about to pass the cannon.
        """
        cand = [(l, x, y) for (l, x, y) in letters
                if l in ms and reachable(x, y)
                and path_clear((x, y, l), letters, hazards)]
        if not cand:
            return None
        return max(cand, key=lambda z: z[2])   # farthest from cannon = highest y

    done, total = progress()
    print("[info] starting parashoot at %d/%d, lives=%d" % (done, total, lives()))
    # Time, not scan passes: 600 passes was 10-20 minutes on a slow (headless WebGL)
    # client. Nothing fired for STALL_S means the board is not playable right now;
    # the runner decides what to do next (retry, or fail with this reason).
    STALL_S = 60.0
    last_shot = time.time()
    committed = None
    # The counter, the lost popup and the word's mask change only when a shot
    # lands (or the game ends), so they are re-read every STATE_S or right after
    # a hit - not on every pass. A pass is then the sky (one listing + the
    # letters in the band) and the barrel angle, which is what aiming needs;
    # the five extra round trips per pass were half the pass on WebGL
    # (01/12/2026: 20-130 s per letter, the timer won at 6/12).
    STATE_S = 1.5
    state_at = 0.0
    ms = set()
    # A shot is watched for LASER_S (the beam's flight), and no second shot goes
    # out within FIRE_COOLDOWN of the last one: one beam in the air at a time.
    LASER_S = 0.9
    FIRE_COOLDOWN = 1.0
    last_fire = 0.0

    while True:
        if time.time() - last_fire < FIRE_COOLDOWN:
            time.sleep(0.1)
            continue
        if time.time() - state_at >= STATE_S:
            state_at = time.time()
            done, total = progress()
            if total and done >= total:
                print("[info] all %d words complete." % total)
                break
            if lost():
                print("[ERROR] parashoot: the game was lost (FailureFeedbackPopup) at %d/%d, lives=%d"
                      % (done, total, lives()))
                return
            ms = missing()
        if time.time() - last_shot > STALL_S:
            print("[warn] parashoot: no clean shot for %.0fs at %d/%d, lives=%d — stopping."
                  % (time.time() - last_shot, done, total, lives()))
            return

        if not ms:
            committed = None
            time.sleep(0.2)                    # between words: the next one is loading
            state_at = 0.0                     # read the new word on the next pass
            continue
        letters, hazards = scene()
        cur_tilt = gun_tilt()

        def try_fire(tl, tx, ty):
            """Fire, WATCH the shot land, and report whether the mask advanced.

            The laser takes a moment to reach the crate. With fast passes the
            solver fired again before the first beam landed; the second beam
            then flew through the gap the first had just made and hit whatever
            was behind - three lives in two minutes (01/12/2026 18:57). So the
            mask is polled for up to LASER_S after a shot, as a player watches
            the shot, and no other shot is taken meanwhile (FIRE_COOLDOWN).
            """
            nonlocal state_at, last_fire
            before, m0 = done, prop("chosenWord")
            fire()
            last_fire = time.time()
            while time.time() - last_fire < LASER_S:
                time.sleep(0.15)
                now, total = progress()
                m1 = prop("chosenWord")
                if m1 != m0 or now != before:
                    print("[act] hit '%s' mask %r->%r prog %d/%d lives=%d"
                          % (tl, m0, m1, now, total, lives()))
                    state_at = 0.0             # the word/mask changed: re-read on the next pass
                    return True
            return False

        # Opportunistic: fire any reachable, clear, missing-letter crate the
        # barrel is ALREADY pointing at -- a free shot needs no travel, so grab
        # it (even if it is not the far crate we are heading for) for speed.
        ready = [(l, x, y) for (l, x, y) in letters
                 if l in ms and reachable(x, y)
                 and abs(desired_tilt(x, y) - cur_tilt) <= ANGLE_TOL
                 and path_clear((x, y, l), letters, hazards)]
        if ready:
            tl, tx, ty = min(ready,
                             key=lambda z: abs(desired_tilt(z[1], z[2]) - cur_tilt))
            last_shot = time.time()
            if try_fire(tl, tx, ty):
                committed = None
            continue

        # Otherwise travel toward the committed crate (kept across passes so the
        # cannon follows one crate instead of swinging between several); prefer
        # the farthest so there is time to aim.
        target = relocate(committed, ms, letters, hazards) or pick(ms, letters, hazards)
        if not target:
            committed = None
            continue
        committed = target
        last_shot = time.time()
        tl, tx, ty = target

        # Closed-loop: one rotation step toward the crate's CURRENT position (it
        # is re-measured every pass, so the aim tracks the still-swaying crate).
        err = desired_tilt(tx, ty) - cur_tilt
        if abs(err) > ANGLE_TOL:
            nudge(err)
            continue
        if path_clear((tx, ty, tl), letters, hazards) and try_fire(tl, tx, ty):
            committed = None

    done, total = progress()
    print("[done] parashoot finished at %d/%d, lives=%d" % (done, total, lives()))
