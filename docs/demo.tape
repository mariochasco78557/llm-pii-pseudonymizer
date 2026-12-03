# Terminal GIF for the README. Run locally with charmbracelet/vhs: `vhs docs/demo.tape`
Output docs/assets/demo.gif
Set Shell "bash"
Set FontSize 15
Set Width 1200
Set Height 760
Set Theme "GitHub Dark"
Set TypingSpeed 40ms
Hide
Type "export PS1='$ ' NO_COLOR= FORCE_COLOR=1 && clear" Enter
Show
Type "pseudo redact examples/family_email.txt 2>/dev/null | head -8" Sleep 300ms Enter
Sleep 2.5s
Type "clear && pseudo demo | tail -22" Sleep 300ms Enter
Sleep 4s
Type "clear && python -m pseudonymizer.evals --quiet" Sleep 300ms Enter
Sleep 3s
