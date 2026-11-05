# import argparse
# import os
# import subprocess
# import sys
# import json
# from pathlib import Path
# from openai import OpenAI

# API_KEY = os.getenv("OPENROUTER_API_KEY")
# BASE_URL = os.getenv("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")


# def execute_tool(tool_object):
#     if tool_object.function.name == "ReadFile":
#         file_path = json.loads(tool_object.function.arguments).get("file_path")
#         if not file_path:
#             raise ValueError("file_path argument is required for ReadFile tool")
#         with open(file_path, "r") as f:
#             return f.read()

#     elif tool_object.function.name == "WriteFile":
#         args = json.loads(tool_object.function.arguments)
#         file_path = args.get("file_path")
#         content = args.get("content")
#         if not file_path or not content:
#             raise ValueError("file_path and content arguments are required for WriteFile tool")
#         with open(file_path, "w") as f:
#             f.write(content)
#             return f"Wrote {content} to {file_path}"

#     elif tool_object.function.name == "Bash":
#         command = json.loads(tool_object.function.arguments).get("command")
#         if not command:
#             raise ValueError("command argument is required for Bash tool")
#         result = subprocess.run(command, shell=True, capture_output=True, text=True)
#         return result.stdout if result.stdout else result.stderr

# def main():
#     parser = argparse.ArgumentParser()
#     parser.add_argument("-p", required=True)
#     args = parser.parse_args()

#     if not API_KEY:
#         raise RuntimeError("OPENROUTER_API_KEY is not set")

#     client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

#     skills_list = list(Path(".claude/skills/").rglob("*.md"))
#     skills = {}
#     for skill_path in skills_list:
#         frontmatter = {}
#         skill_content = skill_path.read_text()
#         if skill_content.startswith("---"):
#                 parts = skill_content.split("---", 2)
#                 if len(parts) >= 3:
#                     frontmatter_content = parts[1].strip()
#                     body_content = parts[2].strip()
#                     for line in frontmatter_content.splitlines():
#                         if ":" in line:
#                             key, value = line.split(":", 1)
#                             frontmatter[key.strip()] = value.strip()
#                     name = frontmatter.get("name")
#                     if name:
#                         skills[name] = {"description": frontmatter.get("description", ""), "body": body_content}

#     user_prompt = args.p
#     for skill_name, skill_info in skills.items():
#         prefix = f"/{skill_name}"
#         if user_prompt == prefix or user_prompt.startswith(f"{prefix} "):
#             remainder = user_prompt[len(prefix):].strip()
#             body = skill_info["body"]
#             user_prompt = f"{body}\n{remainder}".strip() if remainder else body
#             break
#     if skills:
#             system_message = {"role": "system", "content": f"You have access to the following skills:\n\n" + "\n".join(f"- {skill_name}: {skill_info['description']}" for skill_name, skill_info in skills.items())}
        
#     user_message = {"role": "user", "content": args.p}

#     tools = [
#                 { "type": "function",
#                 "function": {
#                     "name": "ReadFile",
#                     "description": "Reads the contents of a file.",
#                     "parameters": {
#                         "type": "object",
#                         "properties": {
#                             "file_path": {
#                                 "type": "string",
#                                 "description": "Absolute path, or a path relative to the agent's current working directory."
#                                 }
#                             },
#                         "required": ["file_path"]
#                         }
#                     }
#                 },
#                 { "type": "function",
#                 "function": {
#                     "name": "WriteFile",
#                     "description": "Writes content to a file.",
#                     "parameters": {
#                         "type": "object",
#                         "properties": {
#                             "file_path": {
#                                 "type": "string",
#                                 "description": "Absolute path, or a path relative to the agent's current working directory."
#                                 },
#                             "content": {
#                                 "type": "string",
#                                 "description": "The content to write to the file."
#                                 }
#                             },
#                         "required": ["file_path", "content"]
#                         }
#                     }
#                 },
#                 { "type": "function",
#                 "function": {
#                     "name": "Bash",
#                     "description": "Executes a bash command.",
#                     "parameters": {
#                         "type": "object",
#                         "properties": {
#                             "command": {
#                                 "type": "string",
#                                 "description": "The bash command to execute."
#                                 }
#                             },
#                         "required": ["command"]
#                         }
#                     }
#                 }
#             ]
    
#     messages = [
#         system_message,
#         user_message
#         ]

#     while True:
#         chat = client.chat.completions.create(
#             model="anthropic/claude-haiku-4.5",
#             messages=messages,
#             tools=tools
#         )

#         if not chat.choices or len(chat.choices) == 0:
#             raise RuntimeError("no choices in response")

#         response = chat.choices[0].message
#         messages.append(response)
#         if not chat.choices[0].message.tool_calls or len(chat.choices[0].message.tool_calls) == 0:
#             print(response.content)
#             exit(0)
#         else:
#             for tool_call in chat.choices[0].message.tool_calls:
#                 tool_response = execute_tool(tool_call)
#                 messages.append({"role": "tool", "content": tool_response, "tool_call_id": tool_call.id})


# if __name__ == "__main__":
#     main()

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
    if tool_object.function.name == "ReadFile":
        file_path = json.loads(tool_object.function.arguments).get("file_path")
        if not file_path:
            raise ValueError("file_path argument is required for ReadFile tool")
        with open(file_path, "r") as f:
            return f.read()

    elif tool_object.function.name == "WriteFile":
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
        return result.stdout if result.stdout else result.stderr


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", required=True)
    args = parser.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    # 1. Parse all skill files inline directly in main
    skills_dir = Path(".claude/skills/")
    skills = {}
    if skills_dir.exists():
        for skill_path in skills_dir.rglob("*.md"):
            skill_content = skill_path.read_text()
            if skill_content.startswith("---"):
                parts = skill_content.split("---", 2)
                if len(parts) >= 3:
                    frontmatter_content = parts[1].strip()
                    body_content = parts[2].strip()

                    frontmatter = {}
                    for line in frontmatter_content.splitlines():
                        if ":" in line:
                            key, value = line.split(":", 1)
                            frontmatter[key.strip()] = value.strip()

                    name = frontmatter.get("name") or skill_path.parent.name
                    if name:
                        skills[name] = {
                            "description": frontmatter.get("description", ""),
                            "body": body_content,
                        }

    # 2. Slash command parsing logic (/onyx -> body content)
    user_prompt = args.p
    for skill_name, skill_info in skills.items():
        prefix = f"/{skill_name}"
        # Match if prompt is exactly "/onyx" or starts with "/onyx "
        if user_prompt == prefix or user_prompt.startswith(f"{prefix} "):
            remainder = user_prompt[len(prefix):].strip()
            body = skill_info["body"]
            user_prompt = f"{body}\n{remainder}".strip() if remainder else body
            break

    # 3. Construct system and user messages
    messages = []
    if skills:
        system_content = "You have access to the following skills:\n\n" + "\n".join(
            f"- {skill_name}: {skill_info['description']}"
            for skill_name, skill_info in skills.items()
        )
        messages.append({"role": "system", "content": system_content})

    messages.append({"role": "user", "content": user_prompt})

    tools = [
        {
            "type": "function",
            "function": {
                "name": "ReadFile",
                "description": "Reads the contents of a file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Absolute path, or a path relative to the agent's current working directory.",
                        }
                    },
                    "required": ["file_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "WriteFile",
                "description": "Writes content to a file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Absolute path, or a path relative to the agent's current working directory.",
                        },
                        "content": {
                            "type": "string",
                            "description": "The content to write to the file.",
                        },
                    },
                    "required": ["file_path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "Bash",
                "description": "Executes a bash command.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The bash command to execute.",
                        }
                    },
                    "required": ["command"],
                },
            },
        },
    ]

    while True:
        chat = client.chat.completions.create(
            model="anthropic/claude-haiku-4.5",
            messages=messages,
            tools=tools,
        )

        if not chat.choices or len(chat.choices) == 0:
            raise RuntimeError("no choices in response")

        response = chat.choices[0].message
        messages.append(response)

        if not response.tool_calls or len(response.tool_calls) == 0:
            print(response.content)
            sys.exit(0)
        else:
            for tool_call in response.tool_calls:
                tool_response = execute_tool(tool_call)
                messages.append(
                    {
                        "role": "tool",
                        "content": tool_response,
                        "tool_call_id": tool_call.id,
                    }
                )


if __name__ == "__main__":
    main()
