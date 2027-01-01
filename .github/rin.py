import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime

PAL = {
    ".": None,
    "O": "#471e24",
    "h": "#8f4950",
    "H": "#c27178",
    "L": "#e6a3a8",
    "s": "#f0bfb0",
    "S": "#fceee6",
    "e": "#1a384a",
    "E": "#458074",
    "g": "#9cc8a5",
    "w": "#ffffff",
    "W": "#f2f4f8",
    "c": "#c5cedd",
    "u": "#505868",
    "T": "#3b414c",
    "p": "#353d4b",
    "P": "#505c70",
    "k": "#20252e",
    "K": "#586274",
}

HEAD = [
    "....OOOOOO....",
    "..OOHLLLLHOO..",
    ".OHLLHHHHHLHO.",
    ".OHLHHHHHHHHO.",
    "OHHHHhHHhHHHO.",
    "OHHhSHhSHhHHO.",
    "OHHSEweSEweHO.",
    "OHhSgEeSgEeHO.",
    ".OhSsSSSSSsO..",
    "..OOhSSSShO...",
]

TORSO = [
    "...ucWTTWcu...",
    "...uWWTTWWu...",
    "....uWTTWu....",
    "....ucWWcu....",
]

TORSO_KICK = [
    "..ucWTTWcu....",
    "..uWWTTWWu....",
    "...uWTTWu.....",
    "...ucWWcu.....",
]

FRAMES = {
    "A": HEAD + TORSO + ["....pppppp....", "...ppp..Ppp...", "..ss......ss..", "..KKk....kKK.."],
    "B": HEAD + TORSO + ["....pppppp....", "....ppPPpp....", "....ss..ss....", "....kKK.kKK..."],
    "C": HEAD + TORSO + ["....pppppp....", "...ppP..ppp...", "...ss....ss...", "..kKK....KKk.."],
    "K": HEAD + TORSO_KICK + ["...pppppp.....", "..ppP..PppPP..", "..ss......ss..", "..kKK......KK."],
}

THEMES = {
    "dark": {
        "text": "#8b949e",
        "empty": "#161b22",
        "flash": "#fff0f2",
        "core": "#fff0f2",
        "edge": "#c27178",
        "levels": ["#161b22", "#522b31", "#85444c", "#b8606a", "#e6858f"],
    },
    "light": {
        "text": "#57606a",
        "empty": "#ebedf0",
        "flash": "#ffffff",
        "core": "#fff5f6",
        "edge": "#a84c55",
        "levels": ["#ebedf0", "#f0d3d6", "#e0a3aa", "#c27178", "#94444b"],
    },
}

LEVELS = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

CELL = 11
GAP = 3
STEP = CELL + GAP
GRID_Y = 20
SCALE = 1.5
SPRITE_W = 14 * SCALE
SPRITE_H = 18 * SCALE
STEP_TIME = 0.095
KICK_TIME = 0.22
WALK_FRAME_TIME = 0.11


def frameRects(rows):
    out = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            ch = row[x]
            if PAL[ch] is None:
                x += 1
                continue
            x0 = x
            while x < len(row) and row[x] == ch:
                x += 1
            out.append(f'<rect x="{x0 * SCALE:g}" y="{y * SCALE:g}" width="{(x - x0) * SCALE:g}" height="{SCALE:g}" fill="{PAL[ch]}"/>')
    return "".join(out)


def fetchCalendar(user, token):
    query = (
        "query($login:String!){user(login:$login){contributionsCollection{"
        "contributionCalendar{totalContributions weeks{contributionDays{"
        "date contributionCount contributionLevel}}}}}}"
    )
    body = json.dumps({"query": query, "variables": {"login": user}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "rin-svg"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def planRoute(active):
    if not active:
        return [], {}
    left = set(active)
    cur = min(left, key=lambda c: (c[0], c[1]))
    left.remove(cur)
    events = [(0.0, KICK_TIME, cur, cur, 1, "kick")]
    breaks = {cur: 0.08}
    t = KICK_TIME
    facing = 1
    while left:
        nxt = min(left, key=lambda c: abs(c[0] - cur[0]) + abs(c[1] - cur[1]) + (0.0 if c[0] >= cur[0] else 1.5))
        left.remove(nxt)
        if nxt[0] != cur[0]:
            dx = nxt[0] - cur[0]
            facing = 1 if dx > 0 else -1
            mid = (nxt[0], cur[1])
            dt = abs(dx) * STEP_TIME
            events.append((t, t + dt, cur, mid, facing, "walk"))
            t += dt
            cur = mid
        if nxt[1] != cur[1]:
            dt = abs(nxt[1] - cur[1]) * STEP_TIME
            events.append((t, t + dt, cur, nxt, facing, "walk"))
            t += dt
            cur = nxt
        events.append((t, t + KICK_TIME, cur, cur, facing, "kick"))
        breaks[cur] = t + 0.08
        t += KICK_TIME
    return events, breaks


def collectMonths(weeks):
    labels = []
    last = None
    count = len(weeks)
    for wi, week in enumerate(weeks):
        days = week["contributionDays"]
        if not days:
            continue
        dt = datetime.strptime(days[0]["date"], "%Y-%m-%d")
        if wi == 0 and dt.day > 20:
            continue
        month = dt.strftime("%b")
        if month != last and wi < count - 1:
            last = month
            mx = wi * STEP
            if not labels or mx - labels[-1][0] >= 28:
                labels.append((mx, month))
    return labels


def rinPos(col, row, width):
    rx = max(0.0, min(float(width - SPRITE_W), col * STEP + (CELL - SPRITE_W) / 2.0))
    ry = max(0.0, GRID_Y + row * STEP + CELL - SPRITE_H - 0.5)
    return rx, ry


def blastSvg(cx, cy, lvl, bt, dur, gridW, gridH, theme):
    parts = []
    scx = cx + CELL / 2.0
    scy = cy + CELL / 2.0
    fill = theme["levels"][lvl]
    p0 = max(0.0, bt / dur)
    p1 = min(1.0, (bt + 0.36) / dur)
    for dx, dy in ((-9, -9), (9, -9), (-9, 9), (9, 9)):
        parts.append(
            f'<rect x="{scx - 1.5:.1f}" y="{scy - 1.5:.1f}" width="3" height="3" fill="{fill}" opacity="0">'
            f'<animate attributeName="opacity" dur="{dur:.2f}s" repeatCount="indefinite" '
            f'keyTimes="0;{max(0.0, p0 - 0.001):.4f};{p0:.4f};{p1:.4f};1" values="0;0;1;0;0"/>'
            f'<animateTransform attributeName="transform" type="translate" dur="{dur:.2f}s" repeatCount="indefinite" '
            f'keyTimes="0;{p0:.4f};{p1:.4f};1" values="0 0;0 0;{dx} {dy};0 0"/></rect>'
        )
    if lvl >= 3:
        b0 = max(0.0, bt / dur)
        b1 = min(1.0, (bt + 0.10) / dur)
        b2 = min(1.0, (bt + 0.42) / dur)
        arm = 28 if lvl == 4 else 18
        hx0 = max(0.0, scx - arm)
        hw = min(float(gridW), scx + arm) - hx0
        vy0 = max(float(GRID_Y), scy - arm)
        vh = min(float(GRID_Y + gridH), scy + arm) - vy0
        kt = f"0;{max(0.0, b0 - 0.001):.4f};{b1:.4f};{b2:.4f};1"
        parts.append(
            f'<rect x="{hx0:.1f}" y="{cy + 3:.1f}" width="{hw:.1f}" height="5" rx="2" fill="{theme["edge"]}" opacity="0">'
            f'<animate attributeName="opacity" dur="{dur:.2f}s" repeatCount="indefinite" keyTimes="{kt}" values="0;0;0.92;0;0"/></rect>'
            f'<rect x="{hx0 + 2:.1f}" y="{cy + 4.2:.1f}" width="{max(2.0, hw - 4):.1f}" height="2.6" rx="1" fill="{theme["core"]}" opacity="0">'
            f'<animate attributeName="opacity" dur="{dur:.2f}s" repeatCount="indefinite" keyTimes="{kt}" values="0;0;1;0;0"/></rect>'
            f'<rect x="{cx + 3:.1f}" y="{vy0:.1f}" width="5" height="{vh:.1f}" rx="2" fill="{theme["edge"]}" opacity="0">'
            f'<animate attributeName="opacity" dur="{dur:.2f}s" repeatCount="indefinite" keyTimes="{kt}" values="0;0;0.92;0;0"/></rect>'
            f'<rect x="{cx + 4.2:.1f}" y="{vy0 + 2:.1f}" width="2.6" height="{max(2.0, vh - 4):.1f}" rx="1" fill="{theme["core"]}" opacity="0">'
            f'<animate attributeName="opacity" dur="{dur:.2f}s" repeatCount="indefinite" keyTimes="{kt}" values="0;0;1;0;0"/></rect>'
        )
    return "".join(parts)


def gridSvg(weeks, breaks, holdEnd, dur, gridW, gridH, theme):
    empty, active, fx = [], [], []
    nWeeks = len(weeks)
    for wi, week in enumerate(weeks):
        cx = wi * STEP
        for di, day in enumerate(week["contributionDays"]):
            cy = GRID_Y + di * STEP
            lvl = LEVELS.get(day["contributionLevel"], 0)
            cnt = day["contributionCount"]
            title = f"{cnt} contribution{'s' if cnt != 1 else ''} on {day['date']}"
            empty.append(
                f'<rect x="{cx}" y="{cy}" width="{CELL}" height="{CELL}" rx="2.2" ry="2.2" fill="{theme["empty"]}">'
                f"<title>{title}</title></rect>"
            )
            if lvl > 0 and (wi, di) in breaks:
                bt = breaks[(wi, di)]
                fill = theme["levels"][lvl]
                kHit = max(0.0, (bt - 0.03) / dur)
                kFlash = min(1.0, (bt + 0.05) / dur)
                kGone = min(1.0, (bt + 0.14) / dur)
                kResp0 = min(1.0, (holdEnd + 0.65 * (wi / max(nWeeks - 1, 1))) / dur)
                kResp1 = min(1.0, kResp0 + 0.025)
                active.append(
                    f'<rect x="{cx}" y="{cy}" width="{CELL}" height="{CELL}" rx="2.2" ry="2.2" fill="{fill}">'
                    f"<title>{title}</title>"
                    f'<animate attributeName="fill" dur="{dur:.2f}s" repeatCount="indefinite" calcMode="discrete" '
                    f'keyTimes="0;{kHit:.4f};{kFlash:.4f};{kResp0:.4f};1" values="{fill};{theme["flash"]};{fill};{fill};{fill}"/>'
                    f'<animate attributeName="opacity" dur="{dur:.2f}s" repeatCount="indefinite" '
                    f'keyTimes="0;{kHit:.4f};{kFlash:.4f};{kGone:.4f};{kResp0:.4f};{kResp1:.4f};1" values="1;1;1;0;0;1;1"/></rect>'
                )
                fx.append(blastSvg(cx, cy, lvl, bt, dur, gridW, gridH, theme))
    return "".join(empty), "".join(active), "".join(fx)


def dedupe(items):
    out = []
    for item in items:
        if out and item[0] <= out[-1][0] + 1e-6:
            out[-1] = item
        else:
            out.append(item)
    return out


def frameTrack(frameEvents, target, dur):
    keys = ["0.0000"]
    vals = ["1" if frameEvents and frameEvents[0][2] == target else "0"]
    for t0, _, name in frameEvents:
        k0 = f"{t0 / dur:.4f}"
        v = "1" if name == target else "0"
        if keys[-1] == k0:
            vals[-1] = v
        elif vals[-1] != v:
            keys.append(k0)
            vals.append(v)
    if keys[-1] != "1.0000":
        keys.append("1.0000")
        vals.append(vals[-1])
    return ";".join(keys), ";".join(vals)


def actorTracks(events, walkEnd, holdEnd, dur, width):
    if not events:
        return "0;1", "0 0;0 0", "0;1", "1 1;1 1", "0 0;0 0", []
    rx0, ry0 = rinPos(*events[0][2], width)
    pos = [(0.0, f"{rx0:.1f} {ry0:.1f}")]
    flips = [(0.0, "1 1", "0 0")]
    frameEvents = []
    seq = ("A", "B", "C", "B")
    for t0, t1, _, p1, facing, kind in events:
        px, py = rinPos(*p1, width)
        pos.append((t1 / dur, f"{px:.1f} {py:.1f}"))
        flips.append((t0 / dur, "1 1" if facing == 1 else "-1 1", "0 0" if facing == 1 else f"{SPRITE_W:g} 0"))
        if kind == "kick":
            frameEvents.append((t0, t1, "K"))
        else:
            cur = t0
            idx = 0
            while cur < t1:
                nxt = min(cur + WALK_FRAME_TIME, t1)
                frameEvents.append((cur, nxt, seq[idx % 4]))
                idx += 1
                cur = nxt
    pxEnd, pyEnd = rinPos(*events[-1][3], width)
    pos.extend([
        (holdEnd / dur, f"{pxEnd:.1f} {max(0.0, pyEnd - 8):.1f}"),
        ((holdEnd + 0.3) / dur, f"{pxEnd:.1f} {pyEnd:.1f}"),
        (1.0, f"{pxEnd:.1f} {pyEnd:.1f}"),
    ])
    flips.append((1.0, flips[-1][1], flips[-1][2]))
    frameEvents.append((walkEnd, dur, "B"))
    pos = dedupe(pos)
    flips = dedupe(flips)
    return (
        ";".join(f"{k:.4f}" for k, _ in pos),
        ";".join(v for _, v in pos),
        ";".join(f"{k:.4f}" for k, _, _ in flips),
        ";".join(fv for _, fv, _ in flips),
        ";".join(ft for _, _, ft in flips),
        frameEvents,
    )


def buildSvg(cal, themeName):
    theme = THEMES[themeName]
    weeks = cal["weeks"]
    gridW = len(weeks) * STEP - GAP
    gridH = 7 * STEP - GAP
    svgH = GRID_Y + gridH + 32
    active = [
        (wi, di)
        for wi, week in enumerate(weeks)
        for di, day in enumerate(week["contributionDays"])
        if LEVELS.get(day["contributionLevel"], 0) > 0
    ]
    events, breaks = planRoute(active)
    walkEnd = events[-1][1] if events else 1.0
    holdEnd = walkEnd + 1.0
    dur = holdEnd + 1.2
    empty, activeSvg, fx = gridSvg(weeks, breaks, holdEnd, dur, gridW, gridH, theme)
    pk, pv, fk, fv, ft, frameEvents = actorTracks(events, walkEnd, holdEnd, dur, gridW)
    layers = "".join(
        f'<use href="#rin-{nm.lower()}" opacity="0">'
        f'<animate attributeName="opacity" dur="{dur:.2f}s" repeatCount="indefinite" calcMode="discrete" '
        f'keyTimes="{ks}" values="{vs}"/></use>'
        for nm in ("A", "B", "C", "K")
        for ks, vs in (frameTrack(frameEvents, nm, dur),)
    )
    defs = "".join(f'<g id="rin-{nm.lower()}">{frameRects(FRAMES[nm])}</g>' for nm in ("A", "B", "C", "K"))
    months = "".join(f'<text x="{mx}" y="{GRID_Y - 8}" class="lbl">{m}</text>' for mx, m in collectMonths(weeks))
    legY = GRID_Y + gridH + 11
    legend = "".join(
        f'<rect x="{gridW - 97 + i * 14}" y="{legY}" width="11" height="11" rx="2.2" ry="2.2" fill="{c}"/>'
        for i, c in enumerate(theme["levels"])
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{gridW}" height="{svgH}" viewBox="0 0 {gridW} {svgH}" '
        f'role="img" aria-label="Rin breaking {cal["totalContributions"]} GitHub contributions">\n'
        f'<style>.lbl{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif;'
        f'font-size:10px;fill:{theme["text"]};}}</style>\n'
        f"<defs>{defs}</defs>\n{months}\n{empty}\n{activeSvg}\n"
        f'<g shape-rendering="crispEdges">{fx}</g>\n'
        f'<g><animateTransform attributeName="transform" type="translate" dur="{dur:.2f}s" repeatCount="indefinite" '
        f'keyTimes="{pk}" values="{pv}"/>'
        f'<g><animateTransform attributeName="transform" type="translate" dur="{dur:.2f}s" repeatCount="indefinite" '
        f'calcMode="discrete" keyTimes="{fk}" values="{ft}"/>'
        f'<g shape-rendering="crispEdges"><animateTransform attributeName="transform" type="scale" dur="{dur:.2f}s" '
        f'repeatCount="indefinite" calcMode="discrete" keyTimes="{fk}" values="{fv}"/>{layers}</g></g></g>\n'
        f'<text x="{gridW - 103}" y="{legY + 9}" class="lbl" text-anchor="end">Less</text>\n'
        f'{legend}\n<text x="{gridW}" y="{legY + 9}" class="lbl" text-anchor="end">More</text>\n</svg>\n'
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", default="quatermeow")
    parser.add_argument("--input", default="")
    parser.add_argument("--outdir", default=".")
    args = parser.parse_args()
    if args.input:
        with open(args.input, "r", encoding="utf-8-sig") as f:
            cal = json.load(f)
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            sys.exit("missing GITHUB_TOKEN")
        cal = fetchCalendar(args.user, token)
    os.makedirs(args.outdir, exist_ok=True)
    for name in ("dark", "light"):
        path = os.path.join(args.outdir, f"rin-{name}.svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(buildSvg(cal, name))
        print(f"WROTE {path}")


if __name__ == "__main__":
    main()
