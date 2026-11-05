from pathlib import Path

if __name__ == "__main__":
    skills_list = list(Path(".claude/skills").rglob("*.md"))

    skills = {}
    for skill_path in skills_list:
        frontmatter = {}
        body = {}
        with open(skill_path, "r") as f:
            skill_content = f.read()
            lines = skill_content.splitlines()
            for line in lines:
                if line.startswith("---"):
                    continue
                if line.startswith("name:"):
                    frontmatter["name"] = line.split("name:")[1].strip()
                if line.startswith("description:"):
                    frontmatter["description"] = line.split("description:")[1].strip()
                else:
                    body["content"] = line
        skills[frontmatter["name"]] = frontmatter
        skills[frontmatter["name"]]["body"] = body

    # print(f"{skills=}")

    system_message = f"You have access to the following skills:\n\n" + "\n".join(f"- {skill_name}: {skill_info['description']}" for skill_name, skill_info in skills.items())

    # system_message = "\n".join(f"-{skill_name}: {skill_info['description']}" for skill_name, skill_info in skills.items())
    print(f"{system_message}")