"""Builds pid.svg, the simulated P&ID for the heat exchanger health demo (E-301 and E-310).

Drawn with the pfd-generator skill's pid_lib. Run: python build_pid.py
"""
from pid_lib import PID, EQ, INK, SUB

d = PID(1400, 1000)
d.title("E-301 / E-310 FEED-EFFLUENT AND PRODUCT COOLER",
        "Simulated demo unit for the heat exchanger health monitor | Product outlet temperature control on cooling water")


def exchanger(x0, x1, y0, y1, channel, tag, detail, chan_w=40):
    """Horizontal shell-and-tube: shell with a channel head on one end (U-tube bundle)."""
    d.add(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" rx="18" fill="{d.SHELL}" stroke="{EQ}" stroke-width="2.2"/>')
    cx0, cx1 = (x0 - chan_w, x0) if channel == "left" else (x1, x1 + chan_w)
    d.add(f'<rect x="{cx0}" y="{y0+6}" width="{chan_w}" height="{y1-y0-12}" fill="#ffffff" stroke="{EQ}" stroke-width="2"/>')
    ym = (y0 + y1) / 2
    d.add(f'<line x1="{cx0}" y1="{ym}" x2="{cx1}" y2="{ym}" stroke="{EQ}" stroke-width="1.4"/>')
    # U-tube hint
    a, b = (x0 + 14, x1 - 30) if channel == "left" else (x0 + 30, x1 - 14)
    d.add(f'<path d="M {a if channel=="left" else b},{ym-14} L {b if channel=="left" else a},{ym-14} '
          f'A 14 14 0 0 {1 if channel=="left" else 0} {b if channel=="left" else a},{ym+14} '
          f'L {a if channel=="left" else b},{ym+14}" fill="none" stroke="#9aa3ae" stroke-width="1.2" stroke-dasharray="5,4"/>')
    cx = (x0 + x1) / 2
    d.txt(cx, ym - 22, tag, size=14, weight="bold", anchor="middle")
    d.txt(cx, ym + 36, detail, size=9.5, fill=SUB, anchor="middle")


def temp(x, y_line, side, tag, dy=44):
    """Temperature transmitter/indicator balloon with an impulse lead to the line."""
    cy = y_line - dy if side == "above" else y_line + dy
    d.lead(x, y_line, x, cy + (22 if side == "above" else -22))
    d.bubble(x, cy, "TI", tag)


def hand_valve_vertical(cx, cy, tag):
    for sy in (-14, 14):
        d.add(f'<path d="M {cx-10},{cy+sy} L {cx+10},{cy+sy} L {cx},{cy} Z" fill="#ffffff" stroke="{EQ}" stroke-width="1.5"/>')
    d.add(f'<line x1="{cx}" y1="{cy}" x2="{cx+22}" y2="{cy}" stroke="{EQ}" stroke-width="1.4"/>')
    d.add(f'<line x1="{cx+22}" y1="{cy-9}" x2="{cx+22}" y2="{cy+9}" stroke="{EQ}" stroke-width="1.6"/>')
    d.txt(cx + 30, cy + 4, tag, size=10.5, weight="bold")
    d.txt(cx + 30, cy + 18, "globe, no block valve", size=9, fill=SUB)


# ---- equipment
exchanger(400, 640, 320, 400, "left", "E-301", "2 shells in series (1-2N), U-tube")
exchanger(860, 1100, 560, 640, "right", "E-310", "1 shell, CW in tubes")
d.add(f'<rect x="800" y="225" width="120" height="50" rx="12" fill="{d.SHELL}" stroke="{EQ}" stroke-width="2"/>')
d.txt(860, 255, "E-302", size=12, weight="bold", anchor="middle")
d.txt(860, 214, "Feed steam heater", size=9.5, fill=SUB, anchor="middle")

# ---- process: reactor effluent (tube side of E-301, shell side of E-310)
d.pipe("M 40,470 L 380,470 L 380,394", d.BLUE, arrow=True)
d.pipe("M 380,326 L 380,200 L 1060,200 L 1060,554", d.BLUE, arrow=True)
d.pipe("M 900,640 L 900,800 L 42,800", d.BLUE, arrow=True)
d.txt(50, 440, "FROM REACTOR R-300", size=11.5, weight="bold", fill=INK)
d.txt(50, 455, "reactor effluent", size=9.5, fill=SUB)
d.txt(130, 785, "TO RUNDOWN TK-320", size=11.5, weight="bold", fill=INK)

# ---- process: feed (shell side of E-301), bypass, steam heater
d.pipe("M 40,540 L 700,540", d.BLUE)
d.pipe("M 610,540 L 610,406", d.BLUE, arrow=True)
d.pipe("M 450,320 L 450,250 L 800,250", d.BLUE)
d.pipe("M 700,540 L 700,250", d.BLUE)
d.pipe("M 920,250 L 1030,250", d.BLUE, arrow=True)
d.txt(50, 525, "FEED FROM T-300", size=11.5, weight="bold", fill=INK)
d.txt(1035, 290, "TO R-300", size=11, weight="bold", fill=INK, anchor="end")
d.pipe("M 900,340 L 900,281", d.RUST, arrow=True)
d.pipe("M 820,275 L 820,334", d.RUST, arrow=True)
d.txt(900, 358, "LP STEAM", size=9.5, fill=SUB, anchor="middle")
d.txt(820, 358, "CONDENSATE", size=9.5, fill=SUB, anchor="middle")

# ---- cooling water (tube side of E-310)
d.pipe("M 1378,700 L 1120,700 L 1120,646", d.CYAN, arrow=True)
d.pipe("M 1120,560 L 1120,470 L 1376,470", d.CYAN, arrow=True)
d.txt(1375, 672, "CWS FROM CT", size=11, weight="bold", fill=INK, anchor="end")
d.txt(1375, 456, "CWR TO CT", size=11, weight="bold", fill=INK, anchor="end")

# ---- signals (drawn before balloons so white fills sit on top)
d.sig("M 780,733 L 780,696")                         # TI-311 -> TIC-311
d.sig("M 780,646 L 780,525 L 1290,525 L 1290,504")   # TIC-311 -> TV-310

# ---- instruments
d.bubble(200, 540, "FT", "305")
d.txt(200, 590, "gpm", size=9, fill=SUB, anchor="middle")
temp(290, 470, "above", "301")
temp(600, 200, "above", "302")
temp(290, 540, "below", "303")
temp(760, 250, "below", "304")
temp(780, 800, "above", "311")
temp(1220, 470, "above", "313")
temp(1190, 700, "below", "312")
d.bubble(1270, 700, "FT", "310")

# PDT-301 across the E-301 shell side
d.lead(510, 428, 510, 400); d.lead(570, 428, 570, 400)
d.add(f'<line x1="510" y1="428" x2="530" y2="438" stroke="{EQ}" stroke-width="1.2"/>')
d.add(f'<line x1="570" y1="428" x2="550" y2="438" stroke="{EQ}" stroke-width="1.2"/>')
d.bubble(540, 458, "PDT", "301")
d.txt(512, 494, "shell side only", size=9, fill=SUB, anchor="end")
# PDT-310 across the E-310 tube side (channel inlet and outlet compartments)
d.lead(1140, 580, 1178, 590); d.lead(1140, 620, 1178, 610)
d.bubble(1200, 600, "PDT", "310")

hand_valve_vertical(700, 430, "HV-302")
d.cvalve(1290, 470, "TV-310", fail="FO", actuator="below", tag_dy=-38)
d.bubble(780, 670, "TIC", "311", shared=True)
d.txt(735, 640, "outlet ≤ 112 °F", size=9, fill=SUB, anchor="end")

# ---- notes
d.notes(45, 868, "DESIGN BASIS (SIMULATED)", [
    "E-301: 650 ft², effluent in tubes, feed in shell, design Rf 0.003. E-310: 900 ft², CW in tubes, design Rf 0.002.",
    "FT-305 meters the feed; effluent flow is the same mass flow, so both E-301 duties use FT-305. TI-304 sits after the bypass tie-in.",
    "Conceptual only: relief, isolation, drains, vents, line numbers and sizing are omitted. No spare shells or online cleaning shown.",
])
d.legend([("Process", d.BLUE, False), ("Steam / condensate", d.RUST, False), ("Cooling water", d.CYAN, False),
          ("DCS signal", d.SIG, True)], y=962)
d.revision("Rev A  |  demo drawing", y=966)
d.save("pid.svg")
