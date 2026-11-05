import argparse
import os
import subprocess
import sys
import json
from pathlib import Path
from openai import OpenAI

API_KEY = os.getenv("OPENROUTER_API_KEY")
BASE_URL = os.getenv("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")


def execute_tool(tool_object):
    if tool_object.function.name == "Read":
        file_path = json.loads(tool_object.function.arguments).get("file_path")
        if not file_path:
            raise ValueError("file_path argument is required for ReadFile tool")
        with open(file_path, "r") as f:
            return f.read()

    elif tool_object.function.name == "Write":
        args = json.loads(tool_object.function.arguments)
        file_path = args.get("file_path")
        content = args.get("content")
        if not file_path or not content:
            raise ValueError("file_path and content arguments are required for WriteFile tool")
        with open(file_path, "w") as f:
            f.write(content)
            return f"Wrote {content} to {file_path}"

    elif tool_object.function.name == "Bash":
        command = json.loads(tool_object.function.arguments).get("command")
        if not command:
            raise ValueError("command argument is required for Bash tool")
        result = subprocess.run(command, shell=True, capture_output=True, text=True)
        if result.stderr:
            return result.stderr
        return result.stdout if result.stdout else result.stderr

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", required=True)
    args = parser.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    skills_list = list(Path(".claude/skills/").rglob("*.md"))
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
                elif line.startswith("name:"):
                    frontmatter["name"] = line.split("name:")[1].strip()
                elif line.startswith("description:"):
                    frontmatter["description"] = line.split("description:")[1].strip()
                else:
                    body["content"] = line
        skills[frontmatter["name"]] = frontmatter
        skills[frontmatter["name"]]["body"] = body

    system_message = {"role": "system", "content": f"You have access to the following skills:\n\n" + "\n".join(f"- {skill_name}: {skill_info['description']}" for skill_name, skill_info in skills.items())}
    user_message = {"role": "user", "content": args.p}

    tools = [
                { "type": "function",
                "function": {
                    "name": "Read",
                    "description": "Reads the contents of a file.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "file_path": {
                                "type": "string",
                                "description": "Absolute path, or a path relative to the agent's current working directory."
                                }
                            },
                        "required": ["file_path"]
                        }
                    }
                },
                { "type": "function",
                "function": {
                    "name": "Write",
                    "description": "Writes content to a file.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "file_path": {
                                "type": "string",
                                "description": "Absolute path, or a path relative to the agent's current working directory."
                                },
                            "content": {
                                "type": "string",
                                "description": "The content to write to the file."
                                }
                            },
                        "required": ["file_path", "content"]
                        }
                    }
                },
                { "type": "function",
                "function": {
                    "name": "Bash",
                    "description": "Executes a bash command.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {
                                "type": "string",
                                "description": "The bash command to execute."
                                }
                            },
                        "required": ["command"]
                        }
                    }
                }
            ]
    
    messages = [
        system_message,
        user_message
        ]

    while True:
        chat = client.chat.completions.create(
            model="anthropic/claude-haiku-4.5",
            messages=messages,
            tools=tools
        )

        if not chat.choices or len(chat.choices) == 0:
            raise RuntimeError("no choices in response")

        response = chat.choices[0].message
        messages.append({"role": "assistant", "content": response.content, "tool_calls": response.tool_calls})
        if not chat.choices[0].message.tool_calls or len(chat.choices[0].message.tool_calls) == 0:
            print(response.content)
            exit(0)
        else:
            for tool_call in chat.choices[0].message.tool_calls:
                tool_response = execute_tool(tool_call)
                messages.append({"role": "tool", "content": tool_response, "tool_call_id": tool_call.id})


if __name__ == "__main__":
    main()
