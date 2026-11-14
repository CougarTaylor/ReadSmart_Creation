"""Create the sample reading files in the samples/ folder.

Run from the backend/ folder:  python scripts/make_samples.py

The passages were written for this project, so they are free to use for
testing and demos. Two files are broken on purpose to show error handling.
"""

import sys
import textwrap
from pathlib import Path

from docx import Document
from fpdf import FPDF

SAMPLES = Path(__file__).resolve().parents[2] / "samples"

HONEYBEES = [
    "How Honeybees Work Together",
    "Honeybees live in large groups called colonies. A single colony can have more than 50,000 bees, but each "
    "bee has a job to do. Some bees clean the hive, some guard the entrance, and others fly out to find food. "
    "Working together helps the whole colony survive.",
    "The queen is the only bee in the colony that lays eggs. During the busiest part of summer, she can lay up to "
    "2,000 eggs in a single day. Worker bees feed her, clean her, and keep her safe. Without a queen, a colony "
    "cannot grow, so the workers take very good care of her.",
    "Most of the bees in a colony are worker bees, and all of them are female. A worker's job changes as she gets "
    "older. Young workers stay inside the hive. They clean the wax cells, feed the baby bees, and build new "
    "honeycomb. Older workers become guards or foragers. Foragers are the bees you see visiting flowers.",
    "The Waggle Dance",
    "When a forager finds flowers full of nectar, she flies back to the hive to tell the others. She does this with "
    "a special movement called the waggle dance. She walks in a straight line while wiggling her body, then circles "
    "back and does it again. The direction of the straight line tells the other bees which way to fly. The longer "
    "she waggles, the farther away the flowers are.",
    "Scientists were amazed when they first figured out what the dance meant. It means bees can share directions "
    "without using any words at all.",
    "Making Honey",
    "Bees make honey from nectar, a sweet liquid inside flowers. A forager sucks up the nectar and carries it home "
    "in a special stomach. Back at the hive, other bees pass the nectar from bee to bee and fan it with their wings "
    "until most of the water dries up. The thick, sweet liquid that is left is honey. The bees store it in wax cells "
    "and cover each cell with a wax cap.",
    "Honey is food for the colony during winter, when there are no flowers. A strong colony may store more honey "
    "than it needs, which is why beekeepers can share some of it without harming the bees.",
]

WATER_CYCLE = [
    "The Water Cycle",
    "The water you drink today might once have been part of a cloud, an ocean, or even a glacier. That is because "
    "Earth's water is always moving in a loop called the water cycle. The same water has been going around this "
    "loop for billions of years.",
    "Evaporation",
    "The water cycle is powered by the sun. When sunlight warms the water in oceans, lakes, and rivers, some of it "
    "turns into an invisible gas called water vapor. The vapor rises into the air. This step is called evaporation. "
    "Plants add water vapor to the air too, by releasing it through tiny holes in their leaves.",
    "Condensation",
    "As water vapor rises higher, the air around it gets colder. Cold air cannot hold as much water vapor, so the "
    "vapor turns back into tiny droplets of liquid water. Billions of these droplets gather together to form "
    "clouds. This step is called condensation. You can see condensation on a cold glass of lemonade on a hot day.",
    "Precipitation",
    "Inside a cloud, the tiny droplets bump into each other and join together. When the drops become too heavy to "
    "float, they fall to the ground. Water that falls from clouds is called precipitation. It can be rain, snow, "
    "sleet, or hail, depending on how cold the air is.",
    "Collection",
    "After precipitation reaches the ground, it collects in oceans, lakes, and rivers, or it soaks into the soil. "
    "Some of it becomes groundwater, which can stay underground for a very long time. Sooner or later, the sun "
    "warms the water again, and the cycle starts over.",
]

VOLCANOES = [
    "Volcanoes",
    "A volcano is an opening in the surface of the Earth where melted rock, gas, and ash can escape. Deep "
    "underground, it is so hot that some rock melts. This melted rock is called magma. Because magma is lighter "
    "than the solid rock around it, it slowly rises toward the surface.",
    "When magma reaches the surface, it is called lava. Lava can be hotter than 1,000 degrees Celsius, which is "
    "several times hotter than a kitchen oven. As lava cools, it hardens into new rock. Over thousands of years, "
    "layers of hardened lava and ash can build a tall mountain.",
    "Not all volcanoes erupt the same way. Some eruptions are quiet, with runny lava that flows slowly downhill. "
    "Others are explosive. In an explosive eruption, gas trapped in thick magma bursts out all at once, shooting "
    "ash and rock high into the sky.",
    "Scientists who study volcanoes are called volcanologists. They measure small earthquakes, changes in the "
    "shape of the ground, and gases coming out of the volcano. These clues help them warn people when an eruption "
    "might be coming.",
    "Volcanoes can be dangerous, but they are also helpful. Volcanic ash breaks down into rich soil that is good "
    "for growing crops. Some countries even use the heat from deep underground near volcanoes to make electricity.",
]


def write_pdf(path: Path, paragraphs: list[str]) -> None:
    pdf = FPDF()
    pdf.set_margins(25, 25)
    pdf.add_page()
    for i, paragraph in enumerate(paragraphs):
        is_title = i == 0
        is_heading = not is_title and len(paragraph.split()) <= 5
        pdf.set_font("Helvetica", style="B" if (is_title or is_heading) else "", size=18 if is_title else 12)
        pdf.multi_cell(0, 9 if is_title else 7, paragraph, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)
    path.write_bytes(bytes(pdf.output()))


def write_docx(path: Path, paragraphs: list[str]) -> None:
    document = Document()
    document.add_heading(paragraphs[0], level=1)
    for paragraph in paragraphs[1:]:
        if len(paragraph.split()) <= 5:
            document.add_heading(paragraph, level=2)
        else:
            document.add_paragraph(paragraph)
    document.save(path)


def write_txt(path: Path, paragraphs: list[str]) -> None:
    # Wrapped at 72 characters like many text files, to show that wrapped lines are rejoined.
    wrapped = [textwrap.fill(p, width=72) for p in paragraphs]
    path.write_text("\n\n".join(wrapped) + "\n", encoding="utf-8")


def write_scanned_pdf(path: Path) -> None:
    """A page with only shapes and no text layer, like a scanned image."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_fill_color(225, 225, 225)
    pdf.rect(25, 25, 160, 12, style="F")
    for row in range(12):
        pdf.rect(25, 50 + row * 10, 160 - (row % 3) * 25, 4, style="F")
    path.write_bytes(bytes(pdf.output()))


def main() -> int:
    SAMPLES.mkdir(exist_ok=True)
    write_pdf(SAMPLES / "honeybees.pdf", HONEYBEES)
    write_docx(SAMPLES / "water-cycle.docx", WATER_CYCLE)
    write_txt(SAMPLES / "volcanoes.txt", VOLCANOES)
    write_scanned_pdf(SAMPLES / "error-scanned-page.pdf")
    (SAMPLES / "error-not-really-a.pdf").write_text("This is a text file that was renamed to end in .pdf.\n")
    for path in sorted(SAMPLES.iterdir()):
        print(f"{path.name:28} {path.stat().st_size:>7,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
