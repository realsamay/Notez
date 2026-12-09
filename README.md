# Notez

<p align="center">
  <img src="assets/notez.png" alt="Notez App Icon" width="128" />
  <br>
  <strong>A fast, simple, and secure desktop notes application for Linux.</strong>
  <br>
  <em>Rich text, circular checklists, tables, inline math, voice notes, images, and one-click exports to PDF, PNG, JPEG, and Markdown — works seamlessly with <strong>@Blink-faceunlock</strong> Face ID.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Desktop-PyQt6%20%2B%20WebEngine-41CD52?style=flat" alt="PyQt6 and WebEngine" />
  <img src="https://img.shields.io/badge/License-GPLv3-blue?style=flat" alt="GPL-3.0-or-later" />
  <img src="https://img.shields.io/badge/Platform-Linux-0078D6?style=flat&logo=linux&logoColor=white" alt="Linux Desktop" />
  <a href="https://blink-faceunlock.vercel.app">
    <img src="https://img.shields.io/badge/Works%20with-Blink%20Face%20ID-FF9F0A?style=flat" alt="Works with Blink Face Unlock" />
  </a>
</p>

---

## Why Notez?

**Notez** is built to be an uncluttered, offline-first personal notebook for Linux desktops (Ubuntu, Linux Mint, Kali, Lubuntu, Debian, Fedora, Arch) where your notes stay local on your machine and exporting clean documents takes one click.

### Works with Blink (`@Blink`)

Need biometric security on your private notes? Notez **works with [@Blink](https://github.com/realsamay/Blink-Faceunlock)** ([blink-faceunlock.vercel.app](https://blink-faceunlock.vercel.app)) automatically:
- **Zero forced setup**: Password note locking works standalone out of the box for every user.
- **Automatic Face ID detection**: When **Blink** is installed on your laptop, the lock popup detects it automatically and offers **Lock with Blink** / **Unlock with Blink** for individual notes via Blink's local Face ID daemon.

---

## Features

- **3-Pane Organization**
  - Overview filters (**All Notes**, **Quick Notes**, **Recently Deleted** with restore & animated deletion), custom folders, and clickable `#tag` extraction.
  - Switch between **List View** and **Gallery Grid View**, pin important notes to the top, and filter instantly with live search.
- **Light Mode & True OLED Black Dark Mode**
  - Switch cleanly between crisp Light Mode and pure `#000000` Dark Mode with automatic persistence and readable text contrast.
- **Rich Text & Structured Blocks**
  - **Headings & Formatting**: `H1`, `H2`, Bold, Italic, Underline, Strikethrough, horizontal dividers, and a custom text color palette (plus adaptive `Auto` color reset).
  - **Circular Checklists**: Vertical stacked circular checklist items with smart `Enter` / `Backspace` behavior.
  - **Dynamic Tables**: Insert editable grid tables and grow them anytime with **+ Add Row** and **+ Add Column**.
  - **Inline Math Calculator**: Type arithmetic expressions ending with `=` (such as `45 * 18 =`) to evaluate inline.
- **Images, Drawings & Voice Recording**
  - **Images**: Add images via the toolbar picker or paste screenshots straight from your clipboard (`Ctrl+V`). Right-click any image to resize (`25%`–`100%` presets or slider) or remove it.
  - **Drawing Canvas**: Built-in sketchpad with selectable pen colors to insert diagrams directly into any note.
  - **Voice Notes**: Record microphone audio with a live voice-synced bar visualizer, muted-microphone detection, and inline audio playback.
- **One-Click Exports (PDF, PNG, JPEG, Markdown)**
  - Export any unlocked note as a multi-page **PDF** document, high-resolution **PNG** / **JPEG** image, or clean **Markdown** (`.md`) file.
  - Configure a **Default Export Folder** in Settings to save exports straight into one directory without repeated save dialogs, and toggle bottom-right **`NOTEZ`** export branding on or off.
- **Privacy & Security**
  - Notes and folders stay local on your device. Lock sensitive notes with a custom password or **Blink Face ID** — locked note previews stay hidden in the sidebar list and search results.

---

## Installation

### Quick Setup (Linux)

```bash
git clone https://github.com/realsamay/Notez.git
cd Notez
chmod +x install.sh
./install.sh
```

`install.sh` creates an isolated Python virtual environment (`.venv`), installs `PyQt6` and `PyQt6-WebEngine`, and registers the **Notez** desktop application launcher (`~/.local/share/applications/notez.desktop`).

### Flatpak (Linux Sandbox Build)

Build and test the local Flatpak package directly from the repository manifest (`packaging/io.github.realsamay.Notez.yml`):

```bash
flatpak run org.flatpak.Builder --user --install --force-clean build-dir packaging/io.github.realsamay.Notez.yml
flatpak run io.github.realsamay.Notez
```

### Launch

- Search for **Notez** in your desktop application menu, or run:

```bash
./.venv/bin/python app.py
```

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + N` | Create a new note |
| `Ctrl + B` / `I` / `U` | Bold / Italic / Underline selected text |
| `Enter` (in checklist) | Add next circular checklist item below |
| `=` (after math expression) | Evaluate math expression inline |
| `Right-click` (on image) | Resize or remove image |
| `Esc` | Close active modal or popup menu |

---

## Verification Tests

Run the automated QtWebEngine end-to-end test suite (uses an isolated temporary storage profile so your real notes are untouched):

```bash
./.venv/bin/python test_notez.py
```

---

## Project Structure

```text
Notez/
├── app.py              # PyQt6 + QtWebEngine desktop shell, export/print handlers & Blink bridge
├── index.html          # Single-page UI, rich editor, media tools, modals & client persistence
├── assets/
│   ├── notez.png       # Application icon
│   ├── screenshots/    # Desktop screenshots for AppStream metadata
│   └── vendor/         # Locally bundled Tailwind, Lucide, and html2canvas (100% offline)
├── packaging/          # Flatpak manifest, desktop entry & AppStream metainfo XML
├── LICENSE             # GPL-3.0-or-later license
├── install.sh          # Linux virtualenv setup & desktop launcher installer
├── requirements.txt    # Python dependencies (PyQt6, PyQt6-WebEngine)
└── test_notez.py       # Automated end-to-end QtWebEngine verification suite
```

---

## Try Other Apps

- **[@Blink — Blink-Faceunlock](https://github.com/realsamay/Blink-Faceunlock)** ([blink-faceunlock.vercel.app](https://blink-faceunlock.vercel.app)) — Offline Face ID screen unlock, App Lock, and AES-256 encrypted vault for Linux & Windows. Works directly with Notez for biometric note locking.
