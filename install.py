#!/usr/bin/env python3
"""이 저장소를 Claude Code 에 연결한다. 저장소를 어디에 받았든 그 위치로 연결한다.

    ./install.py              연결한다
    ./install.py --uninstall  연결한 것을 되돌린다. 지울 것을 먼저 보여 주고 물어본다
    ./install.py --uninstall --yes  묻지 않고 되돌린다

연결할 때 하는 일:

    1. rules/*.md 를 ~/.claude/rules/ 에 바로가기로 건다
    2. skills/<이름>/ 을 ~/.claude/skills/ 에 바로가기로 건다
    3. 프로젝트 전용 폴더의 스킬(~/.claude-local/<프로젝트>/skills/<이름>/)도 같은 곳에 건다
    4. ~/.claude/settings.json 에 hooks/project-local 훅 두 개를 등록한다

여러 번 돌려도 된다. 이미 되어 있는 것은 건너뛴다.
같은 이름의 파일이 이미 있거나 다른 곳을 가리키는 바로가기가 있으면 건드리지 않고 알린다.
settings.json 은 고치기 전에 같은 폴더에 백업한다. 읽을 수 없는 모양이면 고치지 않는다.

--uninstall 은 이 저장소와 프로젝트 전용 폴더를 가리키는 바로가기, 이 저장소의 훅 두 개만 지운다.
사용자가 만든 파일, 다른 곳을 가리키는 바로가기, 다른 훅과 설정은 그대로 둔다.

Claude Code 설정 폴더가 ~/.claude 가 아니면 환경 변수 CLAUDE_CONFIG_DIR 로,
프로젝트 전용 폴더가 ~/.claude-local 이 아니면 CLAUDE_LOCAL_ROOT 로 알려 준다.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.realpath(__file__))
CLAUDE = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
LOCAL_ROOT = os.path.abspath(os.path.expanduser(os.environ.get("CLAUDE_LOCAL_ROOT") or "~/.claude-local"))
HOOK = os.path.join(REPO, "hooks", "project-local")

# (훅 종류, 대상 도구, project-local 에 넘길 말, 제한 시간(초))
HOOKS = [
    ("SessionStart", None, "session-start", 5),
    ("PreToolUse", "Bash", "pre-bash", 10),
]

problems = 0


def say(mark, text):
    print(f"  {mark} {text}")


def short(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def link(source, target):
    """target 이 source 를 가리키게 한다. 사용자가 만든 것은 건드리지 않는다."""
    global problems
    # 저장소를 옮겨서 끊어진 바로가기는 끝이 rules/<이름>, skills/<이름> 으로 같다
    tail = os.sep + os.path.join(os.path.basename(os.path.dirname(source)), os.path.basename(source))
    if os.path.islink(target):
        if os.path.realpath(target) == os.path.realpath(source):
            say("=", f"{short(target)}  이미 연결됨")
            return
        if os.path.exists(target) or not os.path.normpath(os.readlink(target)).endswith(tail):
            problems += 1
            say("!", f"{short(target)}  건너뜀: 다른 곳({os.readlink(target)})을 가리키는 바로가기가 있습니다")
            return
        os.remove(target)  # 이 저장소의 예전 위치를 가리키던 바로가기
        os.symlink(source, target)
        say("+", f"{short(target)}  끊어진 바로가기를 다시 연결함")
        return
    if os.path.lexists(target):
        problems += 1
        say("!", f"{short(target)}  건너뜀: 같은 이름의 파일이 이미 있습니다")
        return
    os.symlink(source, target)
    say("+", f"{short(target)}  연결함")


def link_all():
    rules = os.path.join(CLAUDE, "rules")
    skills = os.path.join(CLAUDE, "skills")
    os.makedirs(rules, exist_ok=True)
    os.makedirs(skills, exist_ok=True)

    print("규칙")
    source_dir = os.path.join(REPO, "rules")
    for name in sorted(os.listdir(source_dir)):
        if name.endswith(".md"):
            link(os.path.join(source_dir, name), os.path.join(rules, name))

    print("스킬")
    source_dir = os.path.join(REPO, "skills")
    for name in sorted(os.listdir(source_dir)):
        if os.path.isfile(os.path.join(source_dir, name, "SKILL.md")):
            link(os.path.join(source_dir, name), os.path.join(skills, name))

    found = project_skills()
    if found:
        print(f"프로젝트 전용 스킬 ({short(LOCAL_ROOT)})")
        for source in found:
            link(source, os.path.join(skills, os.path.basename(source)))


def project_skills():
    """프로젝트 전용 폴더(project.json 이 있는 폴더)에 든 스킬 폴더들."""
    found = []
    try:
        projects = sorted(os.listdir(LOCAL_ROOT))
    except OSError:
        return found
    for project in projects:
        folder = os.path.join(LOCAL_ROOT, project)
        source_dir = os.path.join(folder, "skills")
        if not os.path.isfile(os.path.join(folder, "project.json")) or not os.path.isdir(source_dir):
            continue
        for name in sorted(os.listdir(source_dir)):
            if os.path.isfile(os.path.join(source_dir, name, "SKILL.md")):
                found.append(os.path.join(source_dir, name))
    return found


def hook_command(mode):
    """settings.json 에 적을 명령. 홈 폴더 아래면 $HOME 으로 적는다."""
    home = os.path.expanduser("~")
    path = HOOK
    prefix = ""
    if path.startswith(home + os.sep):
        prefix, path = "$HOME", path[len(home):]
    path = re.sub(r'([\\"$`])', r"\\\1", path)
    return f'"{prefix}{path}" {mode}'


def register_hooks():
    """settings.json 에 훅을 등록한다. 고쳤으면 True."""
    global problems
    print("훅")
    if not os.access(HOOK, os.X_OK):
        problems += 1
        say("!", f"{short(HOOK)}  실행 권한이 없습니다. `chmod +x` 로 권한을 준 뒤 다시 실행하세요")
        return False
    loaded = load_settings()
    if not loaded:
        return False
    path, existed, settings, hooks = loaded

    changed = False
    for event, matcher, mode, timeout in HOOKS:
        wanted = hook_command(mode)
        ours = re.compile(r"""hooks/project-local["']?\s+""" + re.escape(mode) + r"\s*$")
        found = [
            (group, hook)
            for group in hooks.get(event, [])
            if isinstance(group, dict) and isinstance(group.get("hooks"), list)
            for hook in group["hooks"]
            if isinstance(hook, dict) and ours.search(str(hook.get("command", "")))
        ]
        current = [hook for _, hook in found if hook["command"] == wanted]
        if len(found) == 1 and current:
            say("=", f"{event}  이미 등록됨")
        elif found:
            # 하나만 지금 위치로 남기고, 예전 위치를 가리키는 나머지는 지운다
            keep = current[0] if current else found[0][1]
            keep["command"] = wanted
            emptied = []
            for group, hook in found:
                if hook is not keep:
                    group["hooks"][:] = [other for other in group["hooks"] if other is not hook]
                    if not group["hooks"]:
                        emptied.append(group)
            hooks[event][:] = [group for group in hooks[event] if not any(group is gone for gone in emptied)]
            changed = True
            extra = f" (겹친 등록 {len(found) - 1}개 지움)" if len(found) > 1 else ""
            say("+", f"{event}  경로를 지금 위치로 고침{extra}")
        else:
            group = {"matcher": matcher} if matcher else {}
            group["hooks"] = [{"type": "command", "command": wanted, "timeout": timeout}]
            hooks.setdefault(event, []).append(group)
            changed = True
            say("+", f"{event}  등록함")

    if changed:
        save_settings(path, existed, settings)
    return changed


def load_settings():
    """settings.json 을 읽어 (경로, 있었는지, 내용, hooks 항목) 을 돌려준다. 고칠 수 없으면 None."""
    global problems
    path = os.path.realpath(os.path.join(CLAUDE, "settings.json"))
    existed = os.path.exists(path)
    if not existed and os.path.islink(os.path.join(CLAUDE, "settings.json")):
        problems += 1
        say("!", f"{short(path)}  고치지 않음: settings.json 이 없는 파일을 가리키는 바로가기입니다")
        return None
    settings = {}
    if existed:
        try:
            with open(path, encoding="utf-8") as f:
                settings = json.load(f)
        except (OSError, ValueError) as error:
            problems += 1
            say("!", f"{short(path)}  고치지 않음: 읽을 수 없습니다 ({error})")
            return None
    hooks = settings.setdefault("hooks", {}) if isinstance(settings, dict) else None
    if not isinstance(hooks, dict) or any(not isinstance(hooks.get(event, []), list) for event, *_ in HOOKS):
        problems += 1
        say("!", f"{short(path)}  고치지 않음: hooks 항목이 예상한 모양이 아닙니다")
        return None
    return path, existed, settings, hooks


def save_settings(path, existed, settings):
    """백업을 남기고 settings.json 을 한 번에 바꿔 쓴다."""
    if existed:
        stamp = backup = f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
        number = 1
        while os.path.lexists(backup):  # 같은 초에 만든 백업을 덮어쓰지 않는다
            number += 1
            backup = f"{stamp}-{number}"
        shutil.copy2(path, backup)
        say(" ", f"백업: {short(backup)}")
    handle, temp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".settings-")
    with os.fdopen(handle, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
        f.write("\n")
    if existed:
        shutil.copymode(path, temp)
    os.replace(temp, path)


def is_ours(target):
    """바로가기 target 이 이 저장소나 프로젝트 전용 폴더의 규칙·스킬을 가리키는가."""
    pointed = os.path.normpath(os.path.join(os.path.realpath(os.path.dirname(target)), os.readlink(target)))
    parent = os.path.realpath(os.path.dirname(pointed))
    if parent in (os.path.join(REPO, "rules"), os.path.join(REPO, "skills")):
        return True
    # ~/.claude-local/<프로젝트>/skills/<이름>. 설치할 때처럼 project.json 이 있는 프로젝트만 본다
    project = os.path.dirname(parent)
    return (
        os.path.basename(parent) == "skills"
        and os.path.dirname(project) == os.path.realpath(LOCAL_ROOT)
        and os.path.isfile(os.path.join(project, "project.json"))
    )


def unlink_all(dry=False):
    """이 저장소 것인 바로가기를 지운다. dry 면 지울 것만 보여 준다. 지운(지울) 개수를 돌려준다."""
    global problems
    total = 0
    for title, folder in (("규칙", "rules"), ("스킬", "skills")):
        print(title)
        folder = os.path.join(CLAUDE, folder)
        removed = 0
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            names = []
        for name in names:
            target = os.path.join(folder, name)
            if os.path.islink(target) and is_ours(target):
                if not dry:
                    try:
                        os.remove(target)
                    except OSError as error:
                        problems += 1
                        say("!", f"{short(target)}  지우지 못함 ({error})")
                        continue
                removed += 1
                say("-", f"{short(target)}  {'바로가기' if dry else '바로가기를 지움'}")
        if not removed:
            say("=", "지울 바로가기가 없습니다")
        total += removed
    return total


def unregister_hooks(dry=False):
    """settings.json 에서 이 저장소의 훅을 지운다. dry 면 지울 것만 보여 준다. 지운(지울) 개수를 돌려준다."""
    print("훅")
    if not os.path.lexists(os.path.join(CLAUDE, "settings.json")):
        say("=", "settings.json 이 없습니다")
        return 0
    loaded = load_settings()
    if not loaded:
        return 0
    path, existed, settings, hooks = loaded

    total = 0
    for event, _, mode, _ in HOOKS:
        wanted = hook_command(mode)
        ours = re.compile(r"""hooks/project-local["']?\s+""" + re.escape(mode) + r"\s*$")
        removed = 0
        emptied = []  # 우리 훅을 지워서 비게 된 묶음. 원래 비어 있던 묶음은 건드리지 않는다
        for group in hooks.get(event, []):
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                continue
            for hook in list(group["hooks"]):
                command = str(hook.get("command", "")) if isinstance(hook, dict) else ""
                if command == wanted:
                    group["hooks"][:] = [other for other in group["hooks"] if other is not hook]
                    removed += 1
                    if not group["hooks"]:
                        emptied.append(group)
                elif ours.search(command):
                    say("=", f"{event}  남김: 다른 위치를 가리키는 훅입니다 ({command})")
        if removed:
            hooks[event][:] = [group for group in hooks[event] if not any(group is gone for gone in emptied)]
            if not hooks[event]:
                del hooks[event]
            total += removed
            say("-", f"{short(path)} 의 {event} 훅{'' if dry else '  등록을 지움'}")
        else:
            say("=", f"{event}  이 저장소의 훅이 없습니다")

    if total and not dry:
        if not hooks:
            del settings["hooks"]
        save_settings(path, existed, settings)
    return total


def confirmed(count, assume_yes):
    """지워도 되는지 묻는다. 물을 수 없으면 지우지 않는다."""
    print(f"\n위에 - 로 표시한 {count}개를 지웁니다. 다른 파일, 다른 훅, 다른 설정은 건드리지 않습니다.")
    if assume_yes:
        return True
    try:
        answer = input("정말 지울까요? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
        print()
    if answer.strip().lower() in ("y", "yes"):
        return True
    print("지우지 않았습니다.")
    return False


def uninstall(assume_yes):
    global problems
    print("지울 것을 먼저 확인합니다.\n")
    count = unlink_all(dry=True) + unregister_hooks(dry=True)
    if not count:
        print("\n지울 것이 없습니다.")
        return 1 if problems else 0
    if not assume_yes and not sys.stdin.isatty():
        print(f"\n위에 - 로 표시한 {count}개가 지울 대상입니다.")
        print("확인을 받을 수 없는 곳에서 실행되어 지우지 않았습니다. 묻지 않고 지우려면 --yes 를 붙입니다.")
        return 1
    if not confirmed(count, assume_yes):
        return 1 if problems else 0
    problems = 0
    print("\n지웁니다.\n")
    unlink_all()
    unregister_hooks()
    print()
    if problems:
        print(f"지우지 못한 것이 {problems}개 있습니다. 위의 ! 줄을 확인하세요.")
    print("새로 여는 세션부터 적용됩니다.")
    print(f"저장소 폴더, {short(LOCAL_ROOT)}, settings.json 백업 파일은 지우지 않았습니다.")
    return 1 if problems else 0


def main(argv):
    args = argv[1:]
    known = {"--uninstall", "--yes"}
    if set(args) - known or len(args) != len(set(args)) or ("--yes" in args and "--uninstall" not in args):
        print(__doc__)
        return 0 if args in (["-h"], ["--help"]) else 2
    removing = "--uninstall" in args
    print(f"저장소: {REPO}")
    print(f"{'연결을 지울 곳' if removing else '연결할 곳'}: {CLAUDE}\n")
    if removing:
        return uninstall("--yes" in args)
    link_all()
    register_hooks()
    print()
    if problems:
        print(f"건너뛴 것이 {problems}개 있습니다. 위의 ! 줄을 확인하세요.")
    print("새로 여는 세션부터 적용됩니다.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
