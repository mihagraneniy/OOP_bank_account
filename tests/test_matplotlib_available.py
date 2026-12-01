# tests/test_matplotlib_available.py
"""matplotlib установлен и рисует в файл без экрана."""

from matplotlib.figure import Figure


def test_figure_saves_png(tmp_path):
    figure = Figure()
    axes = figure.add_subplot()
    axes.plot([1, 2, 3], [1, 4, 9])

    path = tmp_path / "check.png"
    figure.savefig(path)

    assert path.read_bytes()[:4] == b"\x89PNG"  # «подпись» PNG-файла
