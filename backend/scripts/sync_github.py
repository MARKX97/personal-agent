"""通过 gh CLI 生成 GitHub 项目档案初稿；不会覆盖已有人工档案。"""

import base64
import json
import subprocess
from pathlib import Path

REPOSITORIES = {
    "ai-software-planning-agent": ["MARKX97/ai-software-planning-agent"],
    "moto-diary": ["MARKX97/moto-diary-uniapp", "MARKX97/moto-diary-backend"],
    "mom-spaghetti": ["MARKX97/mom-spaghetti"],
}


def run_gh(repository: str, *args: str) -> str:
    """执行 gh 并返回文本；失败时保留原始错误。"""
    command = ["gh", *args]
    if args[:2] == ("repo", "view"):
        command.append(repository)
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    return result.stdout


def main() -> None:
    output = Path(__file__).resolve().parents[2] / "project_docs"
    output.mkdir(exist_ok=True)
    for project, repositories in REPOSITORIES.items():
        path = output / f"{project}.md"
        if path.exists():
            print(f"保留已有档案：{path}")
            continue
        sections: list[str] = [f"# {project}\n"]
        for repository in repositories:
            metadata = json.loads(
                run_gh(
                    repository,
                    "repo",
                    "view",
                    "--json",
                    "name,description,repositoryTopics,languages,url",
                )
            )
            readme = run_gh(repository, "api", f"repos/{repository}/readme", "--jq", ".content")
            readme_text = base64.b64decode(readme).decode("utf-8", errors="replace")
            languages = ", ".join(item["node"]["name"] for item in metadata.get("languages", []))
            topics = ", ".join(item["name"] for item in (metadata.get("repositoryTopics") or []))
            sections.append(
                f"## {metadata['name']}\n\n仓库：{metadata['url']}\n\n"
                f"描述：{metadata.get('description') or '（未填写）'}\n\n"
                f"技术语言：{languages}\n\nTopics：{topics}\n\n"
                f"### README\n\n{readme_text}\n"
            )
        path.write_text("\n".join(sections), encoding="utf-8")
        print(f"已生成初稿：{path}（请补写关键功能实现、应用场景、踩坑）")


if __name__ == "__main__":
    main()
