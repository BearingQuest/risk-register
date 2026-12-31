# Terminal demo shown in README.md, recorded with VHS (https://github.com/charmbracelet/vhs).
# Re-record from the repository root after a change to what it shows:  vhs docs/readme/demo.tape
# Made-up data in a throwaway folder, which is left behind in the temp directory. No network calls.
# The only file written in this repository is the GIF.
# The hidden part makes a small register with one commit, then a branch. Needs uv sync run once.

Output docs/readme/demo.gif

Require git

Set Shell "bash"
Set FontSize 18
Set Width 1200
Set Height 720
Set Padding 24
Set TypingSpeed 35ms
Set Theme { "name": "Bearing Quest Night", "background": "#10213A", "foreground": "#F4F6F8", "cursor": "#E8894F", "selection": "#2E4A72", "black": "#10213A", "red": "#FF8A80", "green": "#8FD19E", "yellow": "#F2C46B", "blue": "#7DB8F0", "magenta": "#E3A1D6", "cyan": "#7FD6E8", "white": "#C9D3DF", "brightBlack": "#8EA0B5", "brightRed": "#FFB4AB", "brightGreen": "#B5E3C0", "brightYellow": "#F7D99A", "brightBlue": "#A9D0F5", "brightMagenta": "#EFC4E8", "brightCyan": "#A8E6F2", "brightWhite": "#FFFFFF" }

Hide
Type `export PS1='$ ' GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 PATH="$PWD/.venv/bin:$PATH" && demo="$(mktemp -d)" && cp tests/fixtures/config/minimal/*.yaml "$demo" && cd "$demo" && sed -i.bak 's/engineering/security/g' roles.yaml && rm roles.yaml.bak && echo "default_branch: main" >> bearing.yaml && git init -q -b main && git add -A && git -c user.name=Demo -c user.email=demo@example.com commit -q -m "Set up the register" && git switch -q -c add-first-risk && clear`
Enter
Sleep 2s
Show

Type "brg new"
Sleep 300ms
Enter
Sleep 1500ms
Type "1"
Sleep 400ms
Enter
Sleep 700ms
Type "Attacker signs in with a stolen password"
Sleep 400ms
Enter
Sleep 700ms
Type "Because staff reuse passwords, an attacker could sign in to the admin console, so customer data could be exposed."
Sleep 500ms
Enter
Sleep 900ms
Type "1"
Sleep 400ms
Enter
Sleep 1s
Type "3"
Sleep 400ms
Enter
Sleep 1s
Type "4"
Sleep 400ms
Enter
Sleep 3s

Type "clear"
Enter
Sleep 300ms
Type "cat risks/*.yaml"
Sleep 300ms
Enter
Sleep 4s
Type "brg lint"
Sleep 300ms
Enter
Sleep 4s
