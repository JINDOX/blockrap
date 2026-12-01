# Translating Blockrap

Many people who build in the game read English as a second language. A translation of the README helps them, and it is one of the easiest first contributions: you do not need to write any code.

## What to translate

Translate [README.md](../README.md) into your language and save it in the root folder as `README.` plus the language code plus `.md`, for example `README.es.md` for Spanish. The Arabic translation, [README.ar.md](../README.ar.md), is a good model.

## Rules

1. **Translate the words, not the code.** Commands, file names, JSON and everything inside code blocks stay exactly as they are. The tests run the commands and the JSON in every Markdown file, so a changed command fails the tests.
2. **Keep the structure.** Same headings in the same order, same tables, same links. Then readers can compare it with the English page, and the links stay valid.
3. **Point back to the English page.** Put one line near the top that links to `README.md`, so that readers can find the original.
4. **Add your language** to the language line in `README.md`, in the same pull request.
5. **Right-to-left languages** (Arabic, Hebrew, Persian, Urdu): put the text in `<div dir="rtl" lang="ar">` blocks, with your own language code, and keep code blocks outside them, so that code stays left-to-right. See `README.ar.md`.
6. **A machine translation is fine as a first draft** if you read it and fix it. Say in the pull request that a tool helped.
7. **Leave the legal pages in English** (the licence, `SECURITY.md` and the code of conduct). The English text is the one that counts.

## Check and send

Run the project tests before you open the pull request:

```bash
python3 -m unittest discover -s tests -t .
```

Then open a pull request. In it, say which language it is and whether you speak it as your first language. If a maintainer cannot read your language, another reader of that language may be asked to look at the pull request, so the review can take longer than for code.

## Other pages

Only the README is needed to start. If your translation is merged and you want to continue, open an issue before you translate another page, so that the work is not done twice and the page is not changed while you translate it.
