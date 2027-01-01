"""ATimage PXE açılış dosyalarının güvenli hazırlanması ve doğrulanması.

Bu modül ATimage imajlama motorunu çalıştırmaz ve disk imajı dağıtmaz.
Yalnızca ATimage ortamından çıkarılmış açılış dosyalarını yönetir.
"""
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from databases import DATA_DIR
from security import verify_admin_token

router = APIRouter(prefix="/atimage", tags=["ATimage PXE ortamı"])

ATIMAGE_DIR = DATA_DIR / "atimage-boot"
ARCHIVE_LIMIT = 8 * 1024 * 1024 * 1024
EXPANDED_LIMIT = 12 * 1024 * 1024 * 1024
REQUIRED_FILES = (
    "live/vmlinuz",
    "live/initrd.img",
    "live/filesystem.squashfs",
    "EFI/boot/bootx64.efi",
)


def _safe_member(name: str) -> bool:
    path = PurePosixPath(name.replace(chr(92), "/"))
    return (
        not path.is_absolute()
        and bool(path.parts)
        and all(part not in ("", ".", "..") for part in path.parts)
        and ":" not in path.parts[0]
    )


def inspect_environment(root: Path = ATIMAGE_DIR) -> dict:
    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    optional = {
        "legacy_grub_config": (root / "boot/grub/grub.cfg").is_file(),
        "efi_grub_config": (root / "EFI/boot/grub.cfg").is_file(),
    }
    ready = not missing
    return {
        "configured": ready,
        "ready_for_pxe_boot": False,
        "missing_files": missing,
        "required_files": list(REQUIRED_FILES),
        "optional_files": optional,
        "note": (
            "Dosyalar doğrulandı. Gerçek PXE açılışı için BIOS/UEFI ilk-aşama "
            "yükleyicisi ve ATimage initramfs ağ deposu parametreleri ayrıca "
            "doğrulanmalıdır."
        ),
        "imaging_engine": "ATimage",
        "imaging_engine_managed_by_this_app": False,
    }


@router.get("/environment", dependencies=[Depends(verify_admin_token)])
def get_environment_status():
    return inspect_environment()


@router.post("/environment", dependencies=[Depends(verify_admin_token)])
async def upload_environment(file: UploadFile = File(...)):
    filename = Path(file.filename or "").name
    if not filename.lower().endswith(".zip"):
        raise HTTPException(400, "ATimage boot klasörlerini içeren ZIP dosyası yükleyin.")

    ATIMAGE_DIR.parent.mkdir(parents=True, exist_ok=True)
    archive_path = ATIMAGE_DIR.parent / "atimage-environment.uploading"
    staging = ATIMAGE_DIR.parent / "atimage-boot.staging"
    total = 0

    try:
        with archive_path.open("xb") as target:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > ARCHIVE_LIMIT:
                    raise HTTPException(413, "ZIP dosyası 8 GiB sınırını aşıyor.")
                target.write(chunk)

        if total == 0:
            raise HTTPException(400, "Boş ZIP dosyası yüklenemez.")

        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)

        try:
            with zipfile.ZipFile(archive_path) as archive:
                members = archive.infolist()
                expanded = sum(item.file_size for item in members)
                if len(members) > 5000 or expanded > EXPANDED_LIMIT:
                    raise HTTPException(413, "Arşiv içeriği izin verilen sınırı aşıyor.")

                for item in members:
                    if not _safe_member(item.filename):
                        raise HTTPException(400, "ZIP içinde güvenli olmayan dosya yolu var.")
                    mode = (item.external_attr >> 16) & 0o170000
                    if mode == 0o120000:
                        raise HTTPException(400, "ZIP sembolik bağlantı içeremez.")

                # ZIP bazen kökte tek bir klasör taşır; dosya yollarını olduğu gibi koru.
                archive.extractall(staging)
        except zipfile.BadZipFile:
            raise HTTPException(400, "Geçerli bir ZIP arşivi değil.")

        # Tek üst klasörlü arşivleri de destekle.
        root = staging
        children = list(staging.iterdir())
        if len(children) == 1 and children[0].is_dir():
            candidate = children[0]
            if all((candidate / name).is_file() for name in REQUIRED_FILES):
                root = candidate

        status = inspect_environment(root)
        if not status["configured"]:
            raise HTTPException(
                422,
                "ATimage açılış ortamı eksik: " + ", ".join(status["missing_files"]),
            )

        replacement = ATIMAGE_DIR.parent / "atimage-boot.new"
        if replacement.exists():
            shutil.rmtree(replacement)
        if root == staging:
            os.replace(staging, replacement)
        else:
            os.replace(root, replacement)

        if ATIMAGE_DIR.exists():
            shutil.rmtree(ATIMAGE_DIR)
        os.replace(replacement, ATIMAGE_DIR)

        return {
            "message": "ATimage açılış dosyaları doğrulandı ve kaydedildi.",
            "environment": inspect_environment(),
        }
    finally:
        archive_path.unlink(missing_ok=True)
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        await file.close()


@router.get("/environment/files/{relative_path:path}", dependencies=[Depends(verify_admin_token)])
def get_environment_file(relative_path: str):
    root = ATIMAGE_DIR.resolve()
    candidate = (root / relative_path).resolve()
    if root not in candidate.parents or not candidate.is_file():
        raise HTTPException(404, "ATimage açılış dosyası bulunamadı.")
    return FileResponse(candidate, media_type="application/octet-stream")
