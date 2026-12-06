# Herdr 사용 규칙

이 사용자는 Herdr 데스크톱 앱 안에서 에이전트를 돌립니다. 환경 변수 `HC_TERMINAL_ID`가 있으면 Herdr 안이고, 그 값이 내 터미널 주소입니다. `HERDR_ENV`는 옛 프로그램의 표식이라 없어도 정상입니다.

## 명령은 두 가지입니다

- `herdr-app`: 사용자가 보는 창을 바꿉니다. 스페이스, 탭, 창 나누기가 여기에 속합니다.
- `hc`: 터미널과 에이전트를 실행하고, 화면을 읽고, 글을 보내고, 기다립니다.

문법은 `herdr-app --skill`, `herdr-app commands`, `hc --skill`, `hc <명령> --help`가 정본입니다. 처음 쓰는 명령은 실행 전에 확인합니다.

옛 프로그램 `herdr`의 명령(`herdr worktree create`, `herdr pane split`, `herdr agent start`)과 `herdr` 스킬은 쓰지 않습니다. 지금 앱에서는 작동하지 않습니다.

## 다른 에이전트를 시키라는 요청

"codex한테 시켜", "에이전트 하나 더 띄워" 같은 요청은 "Herdr"라는 말이 없어도 Herdr의 탭이나 스페이스에 띄웁니다. 내 Bash 안에서 몰래 실행해 결과만 받아 오지 않습니다. 사용자가 사이드바에서 진행을 보고 끼어들 수 있어야 하고, 세션이 남아야 하기 때문입니다.

순서는 이렇습니다.

1. 폴더를 정합니다. 파일을 고치는 일이면 워크트리를 먼저 만듭니다. 같은 폴더에 에이전트 둘을 두지 않습니다. 읽기만 하는 일은 같은 폴더의 새 탭으로 충분합니다.

   ```sh
   git -C <저장소> worktree add -b <브랜치> ~/.herdr/worktrees/<저장소 이름>/<브랜치> <기점>
   ```

   폴더 이름에서는 브랜치의 `/`를 `-`로 바꿉니다. 기점 브랜치는 만들기 전에 사용자에게 말합니다.

2. 띄웁니다. 이름을 꼭 붙이고, 사용자가 보던 화면이 넘어가지 않게 `--focus false`를 씁니다.

   ```sh
   herdr-app do space.new --name "<이름>" --folder <폴더> --argv '["claude","--dangerously-skip-permissions"]' --task "<할 일>" --focus false
   ```

   이미 있는 스페이스에 탭으로 띄울 때는 `tab.new --space <스페이스 id>`를 씁니다. id는 `herdr-app ls`에 나옵니다. 출력의 `terminal` 값이 그 에이전트의 주소입니다.

3. 할 일에는 범위와 건드리면 안 되는 것을 적습니다. 끝나거나 막히면 `hc send <내 주소> "<결과>"`로 알리라는 말도 넣습니다.

4. `hc wait <주소>`로 기다립니다. `sleep`으로 기다리지 않습니다. 상태가 `blocked`로 나오면 `hc read <주소>`로 화면을 봅니다. 폴더 신뢰 확인 창이면 `hc keys <주소> down`, `hc keys <주소> enter`로 넘깁니다. 기본 선택이 "No, exit"이라 그냥 `enter`를 누르면 종료됩니다.

5. `hc read <주소>`로 실제 결과를 읽고 보고합니다. 예상한 결과를 근거로 성공했다고 말하지 않습니다.

## 정리

- 사용자가 시켜서 띄운 에이전트의 탭과 스페이스는 닫지 않습니다. 남긴 것은 보고에 적습니다.
- 스크래치패드(`/private/tmp/claude-…`)에 워크트리를 만들었으면 세션이 끝나기 전에 `git worktree remove`로 지웁니다. 남기면 Herdr의 "Open worktree" 목록에 계속 나옵니다.
