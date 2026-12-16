#!/usr/bin/env python3
"""End-to-end QtWebEngine self-check for Notez."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from PyQt6.QtCore import QUrl, QTimer, QEventLoop
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QApplication, QMainWindow
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as notez_app


def run_js_sync(page, script):
    loop = QEventLoop()
    result = {}

    def cb(val):
        result["val"] = val
        loop.quit()

    page.runJavaScript(script, cb)
    QTimer.singleShot(8000, loop.quit)
    loop.exec()
    return result.get("val")


def wait_ms(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main():
    qt_app = notez_app.create_application(sys.argv)
    assert qt_app.applicationName() == notez_app.APP_NAME
    assert qt_app.desktopFileName() == notez_app.DESKTOP_FILE_NAME
    icon_sizes = {(s.width(), s.height()) for s in qt_app.windowIcon().availableSizes()}
    assert {(16, 16), (32, 32), (64, 64), (128, 128), (1024, 1024)} <= icon_sizes, f"Missing icon sizes: {icon_sizes}"
    tmpdir = tempfile.TemporaryDirectory()
    notez_app.SETTINGS_PATH = os.path.join(tmpdir.name, "notez_settings.json")
    notez_app.DATA_PATH = os.path.join(tmpdir.name, "notes.json")
    auto_export_dir = os.path.join(tmpdir.name, "exports")

    profile = QWebEngineProfile("NotezSelfTest", None)
    profile.setPersistentStoragePath(os.path.join(tmpdir.name, "storage"))
    profile.setCachePath(os.path.join(tmpdir.name, "cache"))

    win = QMainWindow()
    win.resize(1200, 800)
    view = QWebEngineView(win)
    win.setCentralWidget(view)

    js_errors = []

    class TestNotezPage(notez_app.NotezPage):
        def javaScriptConsoleMessage(self, level, msg, line, src):
            if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                js_errors.append(f"line {line}: {msg}")

    page = TestNotezPage(profile, view)
    win.page = page
    view.setPage(page)
    view.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

    channel = QWebChannel(page)
    bridge = notez_app.NotezBridge(win)
    channel.registerObject("notezBridge", bridge)
    page.setWebChannel(channel)

    downloaded = []
    pdf_done = {"ok": None, "path": None}

    def on_download(dl):
        raw_suggested = dl.downloadFileName() or dl.suggestedFileName() or "Note"
        stem, dot_ext = os.path.splitext(raw_suggested)
        ext = dot_ext.lstrip(".").lower()
        suggested = notez_app._safe_filename(stem, ext) if ext else raw_suggested
        os.makedirs(auto_export_dir, exist_ok=True)
        target = os.path.join(auto_export_dir, suggested)
        dl.setDownloadDirectory(auto_export_dir)
        dl.setDownloadFileName(suggested)
        dl.isFinishedChanged.connect(lambda p=target, d=dl: d.isFinished() and downloaded.append(p))
        dl.accept()

    profile.downloadRequested.connect(on_download)
    page.pdfPrintingFinished.connect(lambda p, ok: pdf_done.update({"ok": ok, "path": p}))
    win.show()

    loaded = QEventLoop()
    view.loadFinished.connect(lambda ok: loaded.quit())
    view.setUrl(QUrl.fromLocalFile(os.path.abspath(os.path.join(os.path.dirname(__file__), "index.html"))))
    QTimer.singleShot(10000, loaded.quit)
    loaded.exec()
    wait_ms(1200)
    if os.environ.get("DISPLAY") and shutil.which("xprop"):
        xprop_out = subprocess.check_output(
            ["xprop", "-id", hex(int(win.winId())), "WM_CLASS", "_NET_WM_ICON"]
        ).decode("utf-8", errors="ignore")
        assert 'WM_CLASS(STRING) = "Notez", "Notez"' in xprop_out, f"Unexpected WM_CLASS: {xprop_out[:200]}"
        assert "Icon (128 x 128):" in xprop_out, "Missing 128x128 X11 _NET_WM_ICON"
    try:
        _run_checks(page, bridge, downloaded, pdf_done, auto_export_dir, js_errors)
    finally:
        view.setPage(None)
        page.deleteLater()
        view.deleteLater()
        win.deleteLater()
        wait_ms(50)
        tmpdir.cleanup()
        qt_app.quit()


def _run_checks(page, bridge, downloaded, pdf_done, auto_export_dir, js_errors):

    # 0. Verify QWebChannel config + Sidebar layout (full-width New Note, header Theme & Settings buttons)
    layout = run_js_sync(page, """
    (() => {
        const aside = document.getElementById('sidebar').getBoundingClientRect();
        const newBtn = document.getElementById('new-note-btn').getBoundingClientRect();
        const themeBtn = document.getElementById('theme-toggle-btn').getBoundingClientRect();
        const aboutBtn = document.getElementById('about-open-btn').getBoundingClientRect();
        return {
            hasBridge: !!notezBridge,
            blinkInstalled,
            newBtnFullWidth: newBtn.width > aside.width * 0.75,
            topControlsInHeader: themeBtn.top < 80 && aboutBtn.top < 80 && newBtn.top > 600,
        };
    })();
    """)
    print("Layout & Bridge check:", layout)
    assert layout["hasBridge"] is True
    assert layout["blinkInstalled"] == notez_app._is_blink_installed()
    assert layout["newBtnFullWidth"] and layout["topControlsInHeader"]

    # 1. Dark Mode full-app + text visibility check
    run_js_sync(page, "if (!document.documentElement.classList.contains('dark')) toggleDarkMode();")
    wait_ms(200)
    dark = run_js_sync(page, """
    (() => ({
        isDark: document.documentElement.classList.contains('dark'),
        sidebarBg: getComputedStyle(document.getElementById('sidebar')).backgroundColor,
        listBg: getComputedStyle(document.getElementById('notes-list-pane')).backgroundColor,
        mainBg: getComputedStyle(document.getElementById('editor-container')).backgroundColor,
        toolbarBg: getComputedStyle(document.getElementById('editor-toolbar')).backgroundColor,
        titleColor: getComputedStyle(document.getElementById('note-title-input')).color,
        editorColor: getComputedStyle(document.getElementById('note-body-editor')).color,
        modalBg: getComputedStyle(document.querySelector('#color-modal > div')).backgroundColor,
        plusBtnBg: getComputedStyle(document.querySelector('button[title="New Folder"]')).backgroundColor,
    }))();
    """)
    print("Dark mode check:", dark)
    assert dark["isDark"] is True
    assert dark["sidebarBg"] == "rgb(0, 0, 0)"
    assert dark["listBg"] == "rgb(0, 0, 0)"
    assert dark["mainBg"] == "rgb(0, 0, 0)"
    assert dark["toolbarBg"] == "rgb(0, 0, 0)"
    assert dark["titleColor"] == "rgb(245, 245, 247)"
    assert dark["editorColor"] == "rgb(245, 245, 247)"
    assert dark["modalBg"] == "rgb(18, 18, 18)"
    assert dark["plusBtnBg"] == "rgba(0, 0, 0, 0)"

    # 2. H1 / H2 + Color modal + Folders + Circular Checklists + Table + Drawing + About/Settings
    fmt = run_js_sync(page, """
    (() => {
        createNewNote();
        const titleEl = document.getElementById('note-title-input');
        titleEl.value = 'QA Test Note';
        updateCurrentNoteTitle();

        const ed = document.getElementById('note-body-editor');
        ed.innerHTML = '<p id="p1">Heading Line</p><p id="p2">Color Word Keep</p><p>#qa_tag #000000</p>';
        ed.focus();

        const r1 = document.createRange();
        r1.selectNodeContents(document.getElementById('p1'));
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(r1);
        saveEditorSelection();
        document.getElementById('btn-h1').dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
        document.getElementById('btn-h1').click();
        const hasH1 = !!ed.querySelector('h1');

        document.getElementById('btn-h1').click();
        const toggledOff = !ed.querySelector('h1');

        document.getElementById('btn-h2').click();
        const hasH2 = !!ed.querySelector('h2');

        const p2Text = document.getElementById('p2').firstChild;
        const r2 = document.createRange();
        r2.setStart(p2Text, 0);
        r2.setEnd(p2Text, 10);
        sel.removeAllRanges();
        sel.addRange(r2);
        document.getElementById('btn-color').dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
        document.getElementById('btn-color').click();
        const modalOpen = !document.getElementById('color-modal').classList.contains('hidden');
        applyTextColor('#FF9F0A');
        const coloredHTML = ed.innerHTML;

        const coloredNode = ed.querySelector('span[style*="color"]');
        if (coloredNode && coloredNode.firstChild) {
            const r3 = document.createRange();
            r3.setStart(coloredNode.firstChild, 0);
            r3.setEnd(coloredNode.firstChild, 5);
            sel.removeAllRanges();
            sel.addRange(r3);
            saveEditorSelection();
            applyTextColor('default');
        }
        const afterAutoHTML = ed.innerHTML;

        openFolderModal();
        document.getElementById('new-folder-name-input').value = 'Recipes';
        confirmCreateFolder();
        toggleFolderDropdown(new Event('click'));
        const folderMenu = document.getElementById('folder-picker-menu');
        const folderMenuBg = getComputedStyle(folderMenu).backgroundColor;
        const firstMenuBtn = folderMenu.querySelector('button');
        const folderMenuItemBg = getComputedStyle(firstMenuBtn).backgroundColor;
        const folderMenuItemColor = getComputedStyle(firstMenuBtn).color;
        const menuItems = Array.from(document.querySelectorAll('#folder-picker-menu button')).map(b => b.innerText.trim());
        const recipesBtn = Array.from(document.querySelectorAll('#folder-picker-menu button')).find(b => b.innerText.includes('Recipes'));
        recipesBtn.click();

        const rEnd = document.createRange();
        rEnd.selectNodeContents(ed);
        rEnd.collapse(false);
        sel.removeAllRanges();
        sel.addRange(rEnd);
        insertChecklist();
        insertChecklist();
        const rows = Array.from(ed.querySelectorAll('.checklist-row'));
        const circleBtn = rows[0].querySelector('.checklist-circle');
        const isCircle = circleBtn.classList.contains('rounded-full');
        circleBtn.click();
        const cbChecked = rows[0].getAttribute('data-checked') === 'true';
        const stackedVertically = rows.length === 2 && rows[1].getBoundingClientRect().top >= rows[0].getBoundingClientRect().bottom - 1;

        insertTable();
        addRowToTable(ed.querySelector('.table-actions button'));
        addColToTable(ed.querySelectorAll('.table-actions button')[1]);
        const tbl = ed.querySelector('table');

        openDrawingCanvas();
        saveDrawing();
        const hasDrawing = !!ed.querySelector('img[src^="data:image/png"]');

        const tags = Array.from(document.querySelectorAll('#tags-list button')).map(b => b.textContent);

        openAboutModal();
        const aboutVisible = !document.getElementById('about-modal').classList.contains('hidden');
        const aboutText = document.getElementById('about-modal').innerText;
        const blinkHref = document.querySelector('#about-modal a[href*="blink-faceunlock.vercel.app"]')?.href || '';
        const hasBrandingToggle = !!document.getElementById('branding-toggle-btn');
        closeAboutModal();

        return {
            hasH1, toggledOff, hasH2, modalOpen,
            hasAmberSpan: coloredHTML.includes('255, 159, 10') || coloredHTML.toLowerCase().includes('#ff9f0a'),
            keptRemainingColor: afterAutoHTML.includes('255, 159, 10'),
            folderMenuBg, folderMenuItemBg, folderMenuItemColor,
            menuItems,
            folderLabel: document.getElementById('folder-picker-label').textContent,
            isCircle, cbChecked, stackedVertically,
            tableRows: tbl.rows.length,
            tableCols: tbl.rows[0].cells.length,
            hasDrawing,
            tags,
            aboutVisible,
            hasBuildNum: aboutText.includes('Build 2026.12.16'),
            blinkHref,
            hasBrandingToggle,
        };
    })();
    """)
    print("Formatting/UI check:", fmt)
    assert fmt["hasH1"] and fmt["toggledOff"] and fmt["hasH2"]
    assert fmt["modalOpen"] and fmt["hasAmberSpan"] and fmt["keptRemainingColor"]
    assert fmt["folderMenuBg"] == "rgb(24, 24, 27)"
    assert fmt["folderMenuItemBg"] != "rgb(239, 239, 239)"
    assert fmt["folderMenuItemColor"] == "rgb(245, 245, 247)"
    assert "Quick Notes" in fmt["menuItems"] and "Recipes" in fmt["menuItems"]
    assert fmt["folderLabel"] == "Recipes"
    assert fmt["isCircle"] and fmt["cbChecked"] and fmt["stackedVertically"]
    assert fmt["tableRows"] == 3 and fmt["tableCols"] == 3
    assert fmt["hasDrawing"] is True
    assert "#qa_tag" in fmt["tags"] and "#000000" not in fmt["tags"]
    assert fmt["aboutVisible"] and fmt["hasBuildNum"] and "blink-faceunlock.vercel.app" in fmt["blinkHref"] and fmt["hasBrandingToggle"]

    # 2b. Image adding (file handler + clipboard paste) + Right-click resize & delete
    run_js_sync(page, """
    (() => {
        const c = document.createElement('canvas');
        c.width = 40; c.height = 40;
        const ctx = c.getContext('2d');
        ctx.fillStyle = '#FF9F0A'; ctx.fillRect(0, 0, 40, 40);
        c.toBlob(blob => {
            const f1 = new File([blob], 'picked.png', { type: 'image/png' });
            handleImageFiles([f1]);
            const f2 = new File([blob], 'pasted.png', { type: 'image/png' });
            handleEditorPaste({ clipboardData: { items: [], files: [f2] }, preventDefault: () => {} });
        }, 'image/png');
    })();
    """)
    wait_ms(400)
    img_ctx_res = run_js_sync(page, """
    (() => {
        const imgsBefore = Array.from(document.querySelectorAll('#note-body-editor img'));
        const target = imgsBefore[imgsBefore.length - 1];
        target.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 400, clientY: 300 }));
        const menuEl = document.getElementById('image-context-menu');
        const menuOpen = !menuEl.classList.contains('hidden');
        const menuBg = getComputedStyle(menuEl).backgroundColor;
        resizeContextImage(50);
        const resizedWidth = target.style.width;
        // Re-open context menu and remove last image
        target.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 400, clientY: 300 }));
        removeContextImage();
        const imgsAfter = document.querySelectorAll('#note-body-editor img').length;
        return { before: imgsBefore.length, menuOpen, menuBg, resizedWidth, after: imgsAfter };
    })();
    """)
    print("Image context menu check:", img_ctx_res)
    assert img_ctx_res["before"] >= 3
    assert img_ctx_res["menuOpen"] and img_ctx_res["menuBg"] == "rgb(24, 24, 27)"
    assert img_ctx_res["resizedWidth"] == "50%"
    assert img_ctx_res["after"] == img_ctx_res["before"] - 1

    # 2c. External link routing check
    opened_urls = []
    orig_open_url = QDesktopServices.openUrl
    QDesktopServices.openUrl = staticmethod(lambda u: (opened_urls.append(u.toString()), True)[1])
    nav_allowed = page.acceptNavigationRequest(QUrl("https://blink-faceunlock.vercel.app"), QWebEnginePage.NavigationType.NavigationTypeLinkClicked, True)
    QDesktopServices.openUrl = orig_open_url
    assert nav_allowed is False and opened_urls == ["https://blink-faceunlock.vercel.app"]

    # 3. Inline Math
    run_js_sync(page, """
    (() => {
        const ed = document.getElementById('note-body-editor');
        const p = document.createElement('p');
        p.textContent = '45 * 18 =';
        ed.appendChild(p);
        const r = document.createRange();
        r.setStart(p.firstChild, p.firstChild.length);
        r.collapse(true);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(r);
        handleEditorKeyDown({key: '='});
    })();
    """)
    wait_ms(80)
    math_res = run_js_sync(page, "document.getElementById('note-body-editor').innerText.includes('810') && !document.getElementById('note-body-editor').innerText.includes('<span')")
    print("Inline math check:", math_res)
    assert math_res is True

    # 4. Lock / wrong password / unlock + Blink Face ID option & lock flow
    lock_res = run_js_sync(page, """
    (() => {
        openSetPasswordModalForNote(activeNoteId);
        const blinkOptionVisible = !document.getElementById('blink-lock-section').classList.contains('hidden');
        closeUnlockModal();

        // Password flow
        toggleLockCurrentNote();
        document.getElementById('note-password-input').value = 'pass123';
        confirmUnlockNote();
        const lockedSnippet = document.getElementById('notes-list').innerText.includes('Locked note');
        openUnlockModalForNote(activeNoteId);
        document.getElementById('note-password-input').value = 'wrong';
        confirmUnlockNote();
        const badErr = document.getElementById('unlock-error').textContent;
        document.getElementById('note-password-input').value = 'pass123';
        confirmUnlockNote();
        const unlocked = !notes.find(n => n.id === activeNoteId).locked;

        // Blink Face ID lock/unlock flow (using verification callback)
        window.onBlinkVerificationResult(activeNoteId, 'lock', true, '');
        const blinkLocked = notes.find(n => n.id === activeNoteId).locked && notes.find(n => n.id === activeNoteId).lockType === 'blink';
        const blinkLockedText = document.getElementById('note-body-editor').innerText.includes('Blink Face ID');
        openUnlockModalForNote(activeNoteId);
        const pwdHiddenInBlinkUnlock = document.getElementById('password-lock-section').classList.contains('hidden');
        window.onBlinkVerificationResult(activeNoteId, 'remove', true, '');
        const blinkRemoved = !notes.find(n => n.id === activeNoteId).locked && !notes.find(n => n.id === activeNoteId).lockType;

        return { blinkOptionVisible, lockedSnippet, badErr, unlocked, blinkLocked, blinkLockedText, pwdHiddenInBlinkUnlock, blinkRemoved };
    })();
    """)
    print("Locking & Blink check:", lock_res)
    assert lock_res["blinkOptionVisible"] is notez_app._is_blink_installed()
    assert lock_res["lockedSnippet"] and lock_res["badErr"] == "Incorrect password." and lock_res["unlocked"]
    assert lock_res["blinkLocked"] and lock_res["blinkLockedText"] and lock_res["pwdHiddenInBlinkUnlock"] and lock_res["blinkRemoved"]

    # 5. Real Voice Recording + Non-silent WebM playback
    run_js_sync(page, "openAudioModal();")
    rec_status = {}
    for _ in range(25):
        wait_ms(200)
        rec_status = run_js_sync(page, """
        (() => ({
            status: document.getElementById('audio-status-text').innerText,
            timer: document.getElementById('audio-timer').innerText,
            recorderState: mediaRecorder ? mediaRecorder.state : 'none',
        }))();
        """) or {}
        if rec_status.get("recorderState") == "recording" and rec_status.get("timer") != "00:00":
            break
    print("Audio recording check:", rec_status)
    assert rec_status.get("recorderState") == "recording", f"Audio recorder failed: {rec_status}"
    run_js_sync(page, "saveAudioNote();")
    wait_ms(500)
    assert run_js_sync(page, "!!document.querySelector('.notez-audio-card[data-audio-src^=\"data:audio/\"]')") is True

    run_js_sync(page, """
    window._toneCardDone = null;
    (async () => {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        await ctx.resume();
        const osc = ctx.createOscillator();
        const dest = ctx.createMediaStreamDestination();
        osc.frequency.value = 440;
        osc.connect(dest);
        osc.start();
        const rec = new MediaRecorder(dest.stream, { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 32000 });
        const chunks = [];
        rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
        rec.start(100);
        await new Promise(r => setTimeout(r, 800));
        await new Promise(r => { rec.onstop = r; rec.stop(); });
        osc.stop();
        const blob = new Blob(chunks, { type: rec.mimeType });
        const dataUrl = await new Promise(res => { const fr = new FileReader(); fr.onloadend = () => res(fr.result); fr.readAsDataURL(blob); });
        insertRecordedAudioIntoNote(dataUrl, 1);
        const cards = document.querySelectorAll('.notez-audio-card[data-duration]');
        const lastCard = cards[cards.length - 1];
        toggleAudioNote(lastCard.querySelector('.audio-play-btn'));
        let pctWidth = '';
        for (let i = 0; i < 15; i++) {
            await new Promise(r => setTimeout(r, 80));
            pctWidth = lastCard.querySelector('.audio-progress').style.width;
            if (pctWidth && pctWidth !== '0%') break;
        }
        if (activeAudioEl) activeAudioEl.pause();
        ctx.close();
        window._toneCardDone = { blobSize: blob.size, pctWidth, hasDurationAttr: lastCard.getAttribute('data-duration') === '1' };
    })();
    """)
    wait_ms(1600)
    tone_res = run_js_sync(page, "window._toneCardDone")
    print("Non-silent audio playback check:", tone_res)
    assert tone_res and tone_res["blobSize"] > 1000 and tone_res["hasDurationAttr"] and tone_res["pctWidth"] not in ("", "0%")

    # 6. Auto Export Dir setting + Branding toggle + Exports (Markdown, PNG, JPEG, PDF without QFileDialog!)
    run_js_sync(page, f"""
    (() => {{
        document.getElementById('export-dir-input').value = {json.dumps(auto_export_dir)};
        saveManualExportFolder();
    }})();
    """)
    wait_ms(200)
    with open(notez_app.SETTINGS_PATH) as f:
        saved_cfg = json.load(f)
    assert saved_cfg["exportDir"] == auto_export_dir

    # Branding toggle check
    assert run_js_sync(page, "document.body.classList.contains('print-branding-enabled')") is True
    run_js_sync(page, "toggleExportBranding();")
    assert run_js_sync(page, "document.body.classList.contains('print-branding-enabled')") is False
    run_js_sync(page, "toggleExportBranding();")
    assert run_js_sync(page, "document.body.classList.contains('print-branding-enabled')") is True

    # Trigger real exports via NotezPage._on_print_requested + profile.downloadRequested
    run_js_sync(page, "exportNoteMarkdown();")
    wait_ms(400)
    run_js_sync(page, "exportAsPNG();")
    wait_ms(1200)
    run_js_sync(page, "exportAsJPEG();")
    wait_ms(1200)
    run_js_sync(page, "exportAsPDF();")
    wait_ms(1500)

    print("Auto-saved files:", downloaded, "PDF:", pdf_done)
    exts = {os.path.splitext(p)[1].lower(): p for p in downloaded}
    assert ".md" in exts and os.path.exists(exts[".md"])
    with open(exts[".md"]) as f:
        md_txt = f.read()
    assert "# QA Test Note" in md_txt and "## Heading Line" in md_txt and "| Header 1" in md_txt and "- [x] Task item" in md_txt

    assert ".png" in exts and os.path.exists(exts[".png"])
    with open(exts[".png"], "rb") as f:
        assert f.read(4) == b"\x89PNG"

    assert ".jpg" in exts and os.path.exists(exts[".jpg"])
    with open(exts[".jpg"], "rb") as f:
        assert f.read(3) == b"\xff\xd8\xff"

    expected_pdf = os.path.join(auto_export_dir, "QA Test Note.pdf")
    assert pdf_done["ok"] is True and pdf_done["path"] == expected_pdf and os.path.exists(expected_pdf)
    with open(expected_pdf, "rb") as f:
        assert f.read(5) == b"%PDF-"

    # 7. Light mode round-trip + Deleting animation & Trash/Restore
    run_js_sync(page, "toggleDarkMode();")
    wait_ms(80)
    light = run_js_sync(page, """
    (() => ({
        isDark: document.documentElement.classList.contains('dark'),
        sidebarBg: getComputedStyle(document.getElementById('sidebar')).backgroundColor,
        mainBg: getComputedStyle(document.getElementById('editor-container')).backgroundColor,
        titleColor: getComputedStyle(document.getElementById('note-title-input')).color,
        editorColor: getComputedStyle(document.getElementById('note-body-editor')).color,
        label: document.getElementById('dark-mode-label').innerText,
    }))();
    """)
    print("Light mode round-trip:", light)
    assert light["isDark"] is False and light["sidebarBg"] == "rgb(240, 240, 242)" and light["mainBg"] == "rgb(246, 246, 246)"

    anim_started = run_js_sync(page, """
    (() => {
        window._qaId = activeNoteId;
        deleteCurrentNote();
        const card = Array.from(document.querySelectorAll('#notes-list [data-note-id]')).find(
            el => el.getAttribute('data-note-id') === window._qaId
        );
        const area = document.getElementById('note-capture-area');
        return !!(card && card.classList.contains('note-deleting-item') && area && area.classList.contains('editor-deleting'));
    })();
    """)
    assert anim_started is True
    wait_ms(300)

    # Verify right editor pane is visible again (opacity === '1') after delete animation when another note remains!
    after_del_vis = run_js_sync(page, """
    (() => {
        const area = document.getElementById('note-capture-area');
        return {
            exists: !!area,
            hasDeletingClass: area ? area.classList.contains('editor-deleting') : null,
            opacity: area ? getComputedStyle(area).opacity : null,
        };
    })();
    """)
    print("After-delete editor visibility:", after_del_vis)
    assert after_del_vis["exists"] and after_del_vis["hasDeletingClass"] is False and after_del_vis["opacity"] == "1"

    # Regression checks:
    # 1) Create new note from active tag + search filter -> visible on both list & right editor
    # 2) Rapid delete -> immediate New Note button click -> New Note stays visible on right
    # 3) Create new note from Empty State
    # 4) Malformed localStorage entry recovery
    new_note_reg = run_js_sync(page, """
    (() => {
        filterTag('#notes');
        document.getElementById('search-input').value = 'nonexistent-filter';
        handleSearch();
        document.getElementById('new-note-btn').click();
        const createdId = activeNoteId;
        const area = document.getElementById('note-capture-area');
        const titleVal = document.getElementById('note-title-input')?.value;
        const visibleInList = !!document.querySelector(`#notes-list [data-note-id="${createdId}"]`);
        const clearedFilters = activeTag === null && searchQuery === '';

        // Rapid delete -> immediate New Note
        deleteCurrentNote();
        document.getElementById('new-note-btn').click();
        const rapidId = activeNoteId;
        return {
            visibleRight: !!area && !area.classList.contains('editor-deleting') && getComputedStyle(area).opacity === '1',
            titleVal,
            visibleInList,
            clearedFilters,
            rapidId,
            firstId: createdId,
        };
    })();
    """)
    wait_ms(300)
    rapid_after = run_js_sync(page, f"""
    (() => {{
        const expectedRapidId = {json.dumps(new_note_reg["rapidId"])};
        const area = document.getElementById('note-capture-area');
        const rapidStillActive = activeNoteId === expectedRapidId;
        const rapidNotTrashed = notes.find(n => n.id === expectedRapidId)?.trashed === false;
        const rapidAreaOpacity = area ? getComputedStyle(area).opacity : null;
        const rapidDeletingClass = area ? area.classList.contains('editor-deleting') : null;

        // Test empty state -> New Note button via no-match search
        document.getElementById('search-input').value = '__zz_no_match_999__';
        handleSearch();
        const emptyShown = document.getElementById('editor-pane-content').innerText.includes('No notes selected or create a note');
        document.getElementById('new-note-btn').click();
        const recoveredArea = document.getElementById('note-capture-area');
        const recoveredTitle = document.getElementById('note-title-input')?.value;
        const recoveredVisible = !!recoveredArea && !recoveredArea.classList.contains('editor-deleting') && getComputedStyle(recoveredArea).opacity === '1';

        // Test malformed localStorage normalization (and restore previous storage)
        const prevSaved = localStorage.getItem('notez_app_data');
        localStorage.setItem('notez_app_data', JSON.stringify([{{ id: 999 }}]));
        const norm = loadNormalizedNotes();
        if (prevSaved !== null) localStorage.setItem('notez_app_data', prevSaved);
        return {{
            rapidStillActive,
            rapidNotTrashed,
            rapidAreaOpacity,
            rapidDeletingClass,
            emptyShown,
            recoveredTitle,
            recoveredVisible,
            normValid: norm.length === 1 && typeof norm[0].title === 'string' && typeof norm[0].body === 'string',
        }};
    }})();
    """)
    print("New note regression checks:", new_note_reg, rapid_after)
    assert new_note_reg["visibleRight"] and new_note_reg["titleVal"] == "New Note" and new_note_reg["visibleInList"] and new_note_reg["clearedFilters"]
    assert rapid_after["rapidStillActive"] and rapid_after["rapidNotTrashed"] and rapid_after["rapidAreaOpacity"] == "1" and rapid_after["rapidDeletingClass"] is False
    assert rapid_after["emptyShown"] and rapid_after["recoveredTitle"] == "New Note" and rapid_after["recoveredVisible"] and rapid_after["normValid"]

    trash_res = run_js_sync(page, """
    (() => {
        const qaId = window._qaId;
        const movedToTrash = notes.find(n => n.id === qaId).trashed === true;
        filterFolder('trash');
        const restoreBtnVisible = !document.getElementById('trash-banner').classList.contains('hidden');
        restoreCurrentNote();
        const restored = notes.find(n => n.id === qaId).trashed === false;
        const emptyTrashText = document.getElementById('editor-pane-content').innerText.includes('No notes selected or create a note');
        return { movedToTrash, restoreBtnVisible, restored, emptyTrashText };
    })();
    """)
    print("Trash/Restore & Delete Animation check:", trash_res)
    assert all(trash_res.values())

    assert not js_errors, f"Unexpected JS errors: {js_errors}"
    _test_persistence_reopen()
    print("ALL NOTEZ END-TO-END CHECKS PASSED!")


def _test_persistence_reopen():
    with tempfile.TemporaryDirectory() as pdir:
        prev_data = notez_app.DATA_PATH
        prev_settings = notez_app.SETTINGS_PATH
        notez_app.DATA_PATH = os.path.join(pdir, "notes.json")
        notez_app.SETTINGS_PATH = os.path.join(pdir, "settings.json")
        try:
            w1 = notez_app.NotezApp()
            assert w1.profile.isOffTheRecord() is False
            w1.showMinimized()
            loaded1 = QEventLoop()
            w1.browser.loadFinished.connect(lambda ok: loaded1.quit())
            QTimer.singleShot(8000, loaded1.quit)
            loaded1.exec()
            wait_ms(800)
            run_js_sync(w1.page, """
            (() => {
                createNewNote();
                document.getElementById('note-title-input').value = 'Persist v1.1 Test';
                updateCurrentNoteTitle();
                document.getElementById('note-body-editor').innerHTML = '<p>Saved across restart</p>';
                updateCurrentNoteBody();
                flushBridgeData();
            })();
            """)
            wait_ms(300)
            assert os.path.exists(notez_app.DATA_PATH)
            w1.close()
            wait_ms(100)

            w2 = notez_app.NotezApp()
            w2.showMinimized()
            loaded2 = QEventLoop()
            w2.browser.loadFinished.connect(lambda ok: loaded2.quit())
            QTimer.singleShot(8000, loaded2.quit)
            loaded2.exec()
            wait_ms(800)
            reloaded = run_js_sync(w2.page, """
            (() => notes.some(n => n.title === 'Persist v1.1 Test' && n.body.includes('Saved across restart')))();
            """)
            w2.close()
            wait_ms(100)
            print("Close-and-reopen persistence check:", reloaded)
            assert reloaded is True
        finally:
            notez_app.DATA_PATH = prev_data
            notez_app.SETTINGS_PATH = prev_settings


if __name__ == "__main__":
    main()
