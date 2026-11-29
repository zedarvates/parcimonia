from zipfile import ZipFile

from tiberium_ai.defense_review import inventory, review


def test_review_keeps_nonmatching_controls_unverified():
    cards = review(domains=["game"], changed_paths=["src/INVENTORY.zig"])["cards"]
    assert [card["id"] for card in cards] == ["game.authority", "game.once", "game.visibility"]
    assert all(card["status"] == "unverified" for card in cards)
    assert cards[-1]["matching_paths"] == []
    assert cards[0]["matching_paths"] == ["src/INVENTORY.zig"]


def test_build_inventory_checks_zip_names_without_extracting(tmp_path):
    path = tmp_path / "game.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("game.exe", b"game")
        archive.writestr("symbols/game.pdb", b"debug")
        archive.writestr(".env", b"PRIVATE_TEST_VALUE")
        archive.writestr("../outside", b"unsafe")
    result = inventory(path)
    assert result["entries_checked"] == 4
    assert result["signals"] == [
        {"path": None, "signal": "unsafe_archive_name"},
        {"path": ".env", "signal": "sensitive_filename"},
        {"path": "symbols/game.pdb", "signal": "debug_or_symbol_filename"},
    ]
    assert list(tmp_path.iterdir()) == [path]


def test_directory_inventory_reports_relative_filenames(tmp_path):
    (tmp_path / "debug.log").write_text("test")
    (tmp_path / "game.pck").write_bytes(b"test")
    result = inventory(tmp_path)
    assert result["entries_checked"] == 2
    assert result["signals"] == [{"path": "debug.log", "signal": "debug_or_symbol_filename"}]
