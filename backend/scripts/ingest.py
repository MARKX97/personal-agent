"""运行离线知识库入库管道。"""

from knowledge_assistant.ai.pipeline.ingest import ingest
from knowledge_assistant.config import Settings


def main() -> None:
    report = ingest(Settings())
    print(f"新增 {report.inserted}，更新 {report.updated}，跳过 {report.skipped}")
    for reason in report.rejected:
        print(f"拦截：{reason}")
    for failure in report.image_ocr_failures:
        print(f"图片 OCR 失败：{failure}")


if __name__ == "__main__":
    main()
