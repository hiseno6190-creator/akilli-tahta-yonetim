from pathlib import Path

from atimage_boot import REQUIRED_FILES, inspect_environment


def test_environment_requires_kernel_initrd_squashfs_and_uefi(tmp_path):
    result = inspect_environment(tmp_path)
    assert result["configured"] is False
    assert set(result["missing_files"]) == set(REQUIRED_FILES)
    assert result["ready_for_pxe_boot"] is False


def test_environment_validates_required_atimage_files(tmp_path):
    for name in REQUIRED_FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test")

    result = inspect_environment(tmp_path)
    assert result["configured"] is True
    # Dosya varlığı tek başına gerçek PXE uyumluluğunu kanıtlamaz.
    assert result["ready_for_pxe_boot"] is False
    assert result["imaging_engine"] == "ATimage"
    assert result["imaging_engine_managed_by_this_app"] is False
