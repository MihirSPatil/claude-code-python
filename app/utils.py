import json
import os
import subprocess


def get_tools():
    tools = [
        {
            "type": "function",
            "function": {
                "name": "Read",
                "description": "Read and return the contents of a file",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "The path to the file to read",
                        }
                    },
                    "required": ["file_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "Write",
                "description": "Write content to a file",
                "parameters": {
                    "type": "object",
                    "required": ["file_path", "content"],
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "The path of the file to write to",
                        },
                        "content": {
                            "type": "string",
                            "description": "The content to write to the file",
                        },
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "Bash",
                "description": "Execute a shell command",
                "parameters": {
                    "type": "object",
                    "required": ["command"],
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The command to execute",
                        }
                    },
                },
            },
        },
    ]
    return tools


def get_skills():
    path = ".claude/skills/"
    res = []
    for folder, folders_in, files_in in os.walk(path):
        for folder_in in folders_in:
            with open(f"{folder}{folder_in}/SKILL.md") as file:
                lines = file.readlines()
                name = lines[1].replace("name: ", "").replace("\n", "")
                description = lines[2].replace("description: ", "").replace("\n", "")
                res.append("- " + name + ": " + description)
    return res


def parse_arguments(raw):
    """Turn tool-call arguments into a dict, whatever form they arrive in."""
    if raw is None or raw == "" or raw == b"":
        return {}  # some models send empty args for no-arg tools

    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")  # bytes -> str

    if isinstance(raw, str):
        parsed = json.loads(raw)
        # Handle double-encoded JSON: the first loads gives back a string
        if isinstance(parsed, str):
            parsed = json.loads(parsed)
        return parsed

    if isinstance(raw, dict):
        return raw  # already parsed by the runtime

    raise TypeError(f"Unsupported arguments type: {type(raw)}")


def read_file(file_path: str) -> str:
    with open(file_path) as file:
        return file.read()


def write_file(file_path: str, content: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
    with open(file_path, "w") as file:
        file.write(content)

    return f"Successfully wrote to {file_path}"


def bash(command: str) -> str:
    result = subprocess.run(
        command, shell=True, capture_output=True, text=True, check=False
    )
    return result.stdout if result.stdout else result.stderr