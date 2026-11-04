import argparse
import os
import sys
import json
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
    else:
        raise ValueError(f"Unknown tool: {tool_object.function.name}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", required=True)
    args = parser.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    chat = client.chat.completions.create(
        model="anthropic/claude-haiku-4.5",
        messages=[{"role": "user", "content": args.p}],
        tools=[
            { "type": "function",
             "function": {
                "name": "ReadFile",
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
            }
        ],
    )

    if not chat.choices or len(chat.choices) == 0:
        raise RuntimeError("no choices in response")

    # You can use print statements as follows for debugging, they'll be visible when running tests.
    print("Logs from your program will appear here!", file=sys.stderr)

    response = []
    print("before", chat)
    while True:
        response = {"role": "user", "content": chat.choices[0].message.content}
        chat.choices[0].message.append(response)
        break
    print("after", chat)
    # response.append({"role": "user", "content": chat.choices[0].message.content})
    # while True:
    #     response = client.chat.completetions.create(
    #         model="anthropic/claude-haiku-4.5",
    #         messages=[{"role": "user", "content": args.p}],
    #         tools=[
    #             { "type": "function",
    #              "function": {
    #                 "name": "ReadFile",
    #                 "description": "Reads the contents of a file.",
    #                 "parameters": {
    #                     "type": "object",
    #                     "properties": {
    #                         "file_path": {
    #                             "type": "string",
    #                             "description": "Absolute path, or a path relative to the agent's current working directory."
    #                             }
    #                         },
    #                     "required": ["file_path"]
    #                     }
    #                 }
    #             }
    #         ],
    #     )

    #     response.choices[0].message.append

    #     if not response.choices[0].message.tool_call or len(response.choices[0].message.tool_call) == 0:
    #         print(response.choices[0].message.content)
    # if not chat.choices[0].message.tool_calls:
    #     print(f"{chat.choices[0].message.tool_calls=}")
    # for tool_call in chat.choices[0].message.tool_calls:
    #     tool_response = execute_tool(tool_call)
    #     print(f"{tool_response=}")
    # response.append(chat.choices[0].messages)

    # tool_name = chat.choices[0].message.tool_calls[0].function.name    
    # if not chat.choices[0].message.tool_calls or len(chat.choices[0].message.tool_calls) == 0:
    #     print(chat.choices[0].message.content)
    # else:
    #     tool_args = json.loads(chat.choices[0].message.tool_calls[0].function.arguments)
    #     with open(tool_args["file_path"], "r") as f:
    #         file_content = f.read()


if __name__ == "__main__":
    main()
