prompt = "/falcon /atlas 3706"
prompt = "/falcon 3706 /atlas"


if __name__ == "__main__":
    split_prompt = prompt.split()
    skill, args = [], []
    prev_idx = 0
    for idx, token in enumerate(split_prompt, start=1):
        if token.startswith("/") and idx - prev_idx == 1:
            skill.append(token.strip("/"))
            prev_idx += 1
        else:
            args.append(token)
