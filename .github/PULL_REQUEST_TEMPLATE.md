## Summary

- What template, script fix, or doc change does this PR make?

## Checklist

- [ ] Edited source JSON (`site.config.json` / `content/*.json`), not generated Markdown directly
- [ ] No binary images or videos committed inside `cases/`, `content/`, or `categories/`
- [ ] All external CMS images use the approved R2 prefix (`https://awesome.raphael.app/materials/`)
- [ ] Ran `python3 scripts/build_readme.py`, `python3 scripts/validate.py`, `python3 scripts/build_readme.py --check`, and `python3 -m unittest discover -s tests -v`
