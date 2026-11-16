import logging
from pathlib import Path

from dotenv import load_dotenv

from api.ingestion import index_pdf


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def main():
    load_dotenv()
    data_dir = Path(__file__).resolve().parents[1] / "Data"
    pdf_paths = sorted(data_dir.glob("*.pdf"))
    if not pdf_paths:
        raise SystemExit(f"No PDF files were found in {data_dir}.")

    for pdf_path in pdf_paths:
        result = index_pdf(
            pdf_path.name,
            pdf_path.read_bytes(),
            source_identifier=pdf_path.name,
        )
        logger.info(
            "%s: added %s chunks, skipped %s existing chunks",
            pdf_path.name,
            result["chunks_added"],
            result["chunks_skipped"],
        )


if __name__ == "__main__":
    main()
