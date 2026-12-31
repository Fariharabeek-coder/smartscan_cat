"""Cell map of the Kings College CAT front page, on a flattened 1000 x 940 canvas.
Boxes are (x1, y1, x2, y2). Edit these numbers if the college changes the form."""
CANVAS = (1000, 940)

_REG_X = [185, 238, 292, 346, 398, 446, 494, 546, 596, 650, 702, 752, 808]
_A_ROWS = [(554, 605), (605, 656), (656, 707), (707, 759), (759, 812)]
_BC_ROWS = [(6, "a", 556, 607), (6, "b", 607, 657), (7, "a", 657, 708), (7, "b", 708, 759),
            (8, "a", 759, 810), (8, "b", 810, 856)]

CELLS = {f"reg_{i + 1}": (_REG_X[i], 91, _REG_X[i + 1], 150) for i in range(12)}
CELLS.update({
    "cat_type": (380, 0, 800, 62), "semester": (925, 90, 978, 150), "roll_number": (196, 153, 296, 219),
    "year_branch_section": (598, 150, 975, 217), "subject": (208, 218, 975, 284),
    "date_session": (208, 283, 550, 342), "pages_used": (820, 279, 975, 336),
    "part_a_total": (208, 815, 312, 918), "main_total_6": (754, 556, 835, 657),
    "main_total_7": (754, 657, 835, 759), "main_total_8": (754, 759, 838, 856),
    "part_bc_total": (758, 857, 842, 920), "grand_total": (842, 857, 978, 920),
    "grand_total_words": (838, 610, 978, 808),
})
for n, (top, bottom) in enumerate(_A_ROWS, 1):
    CELLS[f"Q{n}_tick"] = (118, top, 213, bottom)
    CELLS[f"Q{n}"] = (213, top, 314, bottom)
for main, sub, top, bottom in _BC_ROWS:
    for div, tick_x, mark_x in (("i", (442, 505), (505, 600)), ("ii", (600, 656), (656, 753))):
        CELLS[f"Q{main}({sub})({div})_tick"] = (tick_x[0], top, tick_x[1], bottom)
        CELLS[f"Q{main}({sub})({div})"] = (mark_x[0], top, mark_x[1], bottom)
