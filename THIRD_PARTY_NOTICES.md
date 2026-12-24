# Third-party notices

job cache's own code is MIT-licensed (see [LICENSE](LICENSE)). It also contains or uses the
following third-party material.

## Heroicons (settings icon)

The "settings" (cog) icon path in `frontend/app.js` comes from Heroicons
(https://heroicons.com), used under the MIT License:

```
MIT License

Copyright (c) Tailwind Labs, Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Python dependencies (installed, not bundled)

Pinned in `requirements.txt`: FastAPI (MIT), Uvicorn (BSD-3-Clause), PyYAML (MIT), pypdf
(BSD-3-Clause, reads CV PDFs), and
their dependencies. They're downloaded into `.venv` at install time, not shipped here.

## Job data

Job postings come from each board's public API at run time and stay on the user's
computer. They belong to the boards and employers that published them; job cache doesn't
redistribute them. Test fixtures in `backend/tests/fixtures/` are small synthetic samples.
