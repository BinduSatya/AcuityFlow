# PDF export fonts

These regular Noto Sans fonts are bundled for review PDF rendering. Copyright
2022–2025 The Noto Project Authors. The files are licensed under the SIL Open
Font License 1.1 in `LICENSE`; original source projects:

- Latin: [Noto Latin Greek Cyrillic](https://github.com/notofonts/latin-greek-cyrillic)
- Arabic: [Noto Arabic](https://github.com/notofonts/arabic)
- Bengali: [Noto Bengali](https://github.com/notofonts/bengali)
- Devanagari: [Noto Devanagari](https://github.com/notofonts/devanagari)
- Gujarati: [Noto Gujarati](https://github.com/notofonts/gujarati)
- Gurmukhi: [Noto Gurmukhi](https://github.com/notofonts/gurmukhi)
- Hebrew: [Noto Hebrew](https://github.com/notofonts/hebrew)
- Kannada: [Noto Kannada](https://github.com/notofonts/kannada)
- Malayalam: [Noto Malayalam](https://github.com/notofonts/malayalam)
- Oriya: [Noto Oriya](https://github.com/notofonts/oriya)
- Tamil: [Noto Tamil](https://github.com/notofonts/tamil)
- Telugu: [Noto Telugu](https://github.com/notofonts/telugu)

Pillow's RAQM engine shapes lines using HarfBuzz, and each page is rasterized at
3x resolution. A transparent Unicode text layer keeps the original text
searchable and copyable. The bundled fonts do not cover CJK or emoji; PDF export
returns an explicit unsupported-character error for missing glyphs. DOCX and
XLSX retain their existing Unicode behavior.
