import XCTest

final class CompanionUITests: XCTestCase {
    @MainActor func clearSavedComputers(_ app:XCUIApplication) {
        let connectionTab = app.tabBars.buttons["连接"].exists ? app.tabBars.buttons["连接"] : app.tabBars.buttons["Connection"]
        if connectionTab.exists {connectionTab.tap()}
        // Keychain pairings can survive a simulator uninstall. Remove only the
        // test app's saved computers through its real UI before each scenario.
        for _ in 0..<12 {
            let remove=app.buttons.matching(NSPredicate(format:"identifier BEGINSWITH 'computer-remove-'")).firstMatch
            guard remove.exists else {break}
            let id=remove.identifier
            app.buttons[id].tap()
            let unpair = app.buttons["解除配对"].exists ? app.buttons["解除配对"] : app.buttons["Unpair"]
            unpair.tap()
            let removed=expectation(for:NSPredicate(format:"exists == false"),evaluatedWith:app.buttons[id])
            wait(for:[removed],timeout:5)
        }
    }
    func fixture(_ path:String) throws -> [String:Any] {
        let done = expectation(description:path);var result: [String:Any] = [:];var failure: Error?
        URLSession.shared.dataTask(with:URL(string:"http://127.0.0.1:18769"+path)!) { data,_,error in
            failure = error;if let data { result = (try? JSONSerialization.jsonObject(with:data)) as? [String:Any] ?? [:] };done.fulfill()
        }.resume();wait(for:[done],timeout:15);if let failure { throw failure };return result
    }
    @MainActor private func chooseLanguage(_ name: String, in app: XCUIApplication) {
        let picker = app.buttons["phone-language-picker"]
        if !picker.isHittable { app.swipeUp() }
        picker.tap()
        // The menu can change sides after switching layout direction.
        let option = app.buttons[name]
        XCTAssertTrue(option.wait(for: \.isHittable, toEqual: true, timeout:5), name)
        option.coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0.5)).tap()
    }

    @MainActor func testGroupLibrary() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages","(zh-Hans)","-AppleLocale","zh_CN"]
        app.launch()
        clearSavedComputers(app)
        for prefix in ["","/second"] {
            let code = try fixture(prefix+"/pair.json")
            app.open(URL(string:code["url"] as! String)!)
            XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
            _ = try fixture(prefix+"/approve")
            XCTAssertTrue(app.tabBars.buttons["检索"].waitForExistence(timeout:20))
            XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForNonExistence(timeout:20))
        }
        app.tabBars.buttons["检索"].tap()
        app.buttons["联合检索"].tap()
        XCTAssertFalse(app.textFields["关键词"].exists)
        for name in ["Home Mac","Fixture Mac"] {
            let row=app.buttons.matching(NSPredicate(format:"label CONTAINS %@",name)).firstMatch
            XCTAssertTrue(row.waitForExistence(timeout:5),app.debugDescription)
            row.tap()
            let alert=app.alerts.firstMatch
            let field=alert.textFields.firstMatch
            field.tap();field.typeText("Atlas")
            alert.buttons["保存"].tap()
        }
        let input=app.textFields["关键词"]
        XCTAssertTrue(input.waitForExistence(timeout:5),app.debugDescription)
        input.tap();input.typeText("reference")
        app.buttons["搜索 · Atlas"].tap()
        for title in ["Reference fixture","Home-only reference"] {
            let row=app.buttons[title]
            XCTAssertTrue(row.waitForExistence(timeout:12),app.debugDescription)
        }
        app.buttons["Reference fixture"].tap()
        XCTAssertTrue(app.staticTexts["Reference fixture body"].waitForExistence(timeout:10))
    }

    @MainActor func testInterfaceLanguageSurvivesRelaunch() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages","(zh-Hans)","-AppleLocale","zh_CN"]
        app.launch()
        clearSavedComputers(app)

        let code = try fixture("/pair.json")
        app.open(URL(string:code["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let tabs = app.tabBars
        XCTAssertTrue(tabs.buttons["连接"].waitForExistence(timeout:20))
        tabs.buttons["连接"].tap()
        for (name, title, computer) in [
            ("Deutsch", "Verbindung", "Aktueller Computer"), ("Italiano", "Connessione", "Computer attuale"),
            ("Português", "Conexão", "Computador atual"), ("Français", "Connexion", "Ordinateur actuel"),
            ("Español", "Conexión", "Ordenador actual"), ("日本語", "接続", "現在のコンピュータ"),
            ("Русский", "Подключение", "Текущий компьютер"), ("العربية", "الاتصال", "الكمبيوتر الحالي"),
            ("繁體中文", "連線", "當前電腦")
        ] {
            chooseLanguage(name, in:app)
            XCTAssertTrue(app.navigationBars[title].waitForExistence(timeout:8))
            // SwiftUI may insert bidi isolation marks around the interpolated computer name.
            let currentComputer = app.staticTexts.matching(NSPredicate(format:"label CONTAINS %@ AND label CONTAINS %@", computer, "Fixture Mac"))
            XCTAssertTrue(currentComputer.firstMatch.exists, name)
        }
        chooseLanguage("English", in:app)
        XCTAssertTrue(app.navigationBars["Connection"].waitForExistence(timeout:8))
        XCTAssertTrue(app.navigationBars.staticTexts["Connection"].exists)
        XCTAssertTrue(app.staticTexts["Current computer · Fixture Mac"].exists)
        XCTAssertTrue(tabs.buttons["Save"].exists)
        XCTAssertTrue(tabs.buttons["Chat"].exists)
        XCTAssertTrue(tabs.buttons["Search"].exists)

        tabs.buttons["Chat"].tap()
        app.buttons["chat-add-attachment"].tap()
        XCTAssertTrue(app.buttons["Take Photo"].waitForExistence(timeout:5))
        app.coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0.25)).tap()
        tabs.buttons["Save"].tap()
        XCTAssertTrue(app.navigationBars.staticTexts["Quick Capture"].waitForExistence(timeout:5))
        tabs.buttons["Search"].tap()
        XCTAssertTrue(app.navigationBars.staticTexts["Library"].waitForExistence(timeout:5))
        XCTAssertTrue(app.textFields["Search the library or ask a question"].waitForExistence(timeout:5))
        let record = app.buttons.containing(NSPredicate(format:"label CONTAINS 'Reference fixture'")).firstMatch
        XCTAssertTrue(record.waitForExistence(timeout:8))
        record.tap()
        XCTAssertTrue(app.navigationBars.staticTexts["Record Details"].waitForExistence(timeout:5))
        app.terminate()
        app.launch()
        XCTAssertTrue(tabs.buttons["Connection"].waitForExistence(timeout:15))
        tabs.buttons["Connection"].tap()
        XCTAssertTrue(app.staticTexts["Current computer · Fixture Mac"].exists)
        chooseLanguage("简体中文", in:app)
        XCTAssertTrue(app.navigationBars["连接"].waitForExistence(timeout:8))
        tabs.buttons["归档"].tap()
        XCTAssertTrue(app.navigationBars.staticTexts["随手归档"].waitForExistence(timeout:5))
        tabs.buttons["检索"].tap()
        XCTAssertTrue(app.navigationBars.staticTexts["知识库"].waitForExistence(timeout:5))
    }
    @MainActor func testAdditionalLanguagesOnPairingScreen() {
        let app = XCUIApplication()
        app.launch()
        clearSavedComputers(app)
        for (name, scan) in [("Deutsch", "Kopplungscode scannen"), ("Italiano", "Scansiona il codice di abbinamento"),
                             ("Português", "Escanear código de pareamento"), ("Français", "Scanner le code de jumelage"),
                             ("Español", "Escanear el código de enlace"), ("日本語", "ペアリングコードをスキャン"),
                             ("Русский", "Сканировать код сопряжения"), ("العربية", "مسح رمز الاقتران"),
                             ("繁體中文", "掃描 Mac 配對碼")] {
            chooseLanguage(name, in:app)
            XCTAssertTrue(app.buttons[scan].waitForExistence(timeout:5), name)
        }
        app.terminate()
        app.launch()
        XCTAssertTrue(app.buttons["掃描 Mac 配對碼"].waitForExistence(timeout:5))
        chooseLanguage("简体中文", in:app)
    }
    @MainActor func testReviewDemoWithoutPairing() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["-phoneInterfaceLanguage","en"]
        app.launch()
        clearSavedComputers(app)
        let openDemo = app.buttons["open-review-demo"]
        XCTAssertTrue(openDemo.waitForExistence(timeout: 10))
        openDemo.tap()
        let garden = app.buttons["Rain garden checklist"]
        XCTAssertTrue(garden.waitForExistence(timeout: 5))
        let search = app.textFields["Search sample records"]
        search.tap()
        search.typeText("workshop")
        XCTAssertTrue(app.buttons["Community workshop"].exists)
        XCTAssertFalse(garden.exists)

        app.buttons["Archive"].tap()
        let note = app.textViews["Demo note"]
        note.tap()
        note.typeText("Test bench checklist")
        app.buttons["Save to demo library"].tap()
        let archived = app.buttons["Test bench checklist"]
        XCTAssertTrue(archived.waitForExistence(timeout: 5))
        archived.tap()
        XCTAssertTrue(app.staticTexts["Test bench checklist"].exists)
        app.navigationBars.buttons.firstMatch.tap()

        app.buttons["Chat"].tap()
        app.buttons["Ask"].tap()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "check drainage after rain")).firstMatch.waitForExistence(timeout: 5))
        XCTAssertTrue(garden.exists)
        app.buttons["Close"].tap()
        XCTAssertTrue(app.buttons["Scan pairing code"].waitForExistence(timeout: 5))
        openDemo.tap()
        XCTAssertTrue(garden.waitForExistence(timeout: 5))
        XCTAssertFalse(archived.exists)
    }
    @MainActor func testScannerStaysVisibleUntilCancel() throws {
        let app = XCUIApplication();app.launch();clearSavedComputers(app)
        if app.tabBars.buttons["连接"].exists {
            app.tabBars.buttons["连接"].tap();app.buttons["解除手机上的配对"].tap();app.buttons["解除配对"].tap()
        }
        addUIInterruptionMonitor(withDescription: "Camera permission") { alert in
            for name in ["Allow", "允许", "OK", "好"] { if alert.buttons[name].exists { alert.buttons[name].tap();return true } };return false
        }
        app.buttons["扫描 Mac 配对码"].tap()
        let cancel = app.buttons["scanner-cancel"]
        XCTAssertTrue(cancel.waitForExistence(timeout: 10))
        // Permission failure or unavailable simulator camera must keep the scanner visible.
        let closed = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: cancel)
        closed.isInverted = true;wait(for: [closed], timeout: 3)
        cancel.tap();XCTAssertTrue(app.buttons["扫描 Mac 配对码"].waitForExistence(timeout: 10))
    }
    @MainActor func testPairCaptureSearchAndOfflineOutbox() throws {
        addTeardownBlock { _ = try self.fixture("/online") }
        continueAfterFailure = false
        let app = XCUIApplication();app.launch();clearSavedComputers(app)
        if app.tabBars.buttons["连接"].exists {
            app.tabBars.buttons["连接"].tap();app.buttons["解除手机上的配对"].tap();app.buttons["解除配对"].tap()
        }
        addUIInterruptionMonitor(withDescription:"Local network") { alert in
            for name in ["Allow","允许","OK","好"] { if alert.buttons[name].exists { alert.buttons[name].tap();return true } };return false
        }
        let pair = try fixture("/pair.json")
        app.open(URL(string:pair["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        XCTAssertTrue(app.navigationBars["随手归档"].waitForExistence(timeout:20),app.debugDescription)
        app.terminate();app.launch()
        XCTAssertTrue(app.navigationBars["随手归档"].waitForExistence(timeout:20))
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label BEGINSWITH '已连接'")).firstMatch.waitForExistence(timeout:20),app.debugDescription)
        // A short app switch must validate the existing connection rather
        // than paying for another TLS handshake and device discovery.
        let before=try fixture("/connections")
        XCUIDevice.shared.press(.home);app.activate()
        let after=try fixture("/wait-status?after=\(before["status"] as! Int)")
        XCTAssertGreaterThan(after["status"] as! Int,before["status"] as! Int)
        XCTAssertLessThanOrEqual(try XCTUnwrap(after["status_tls"] as? Int),try XCTUnwrap(before["tls"] as? Int),"The foreground status check must reuse an established TLS connection")
        // Reproduce a long suspension with the old gateway going away. The
        // foreground path must rebuild immediately, without terminating the app.
        let beforeLong=try fixture("/connections")
        XCUIDevice.shared.press(.home)
        _ = try fixture("/offline")
        let backgroundElapsed=expectation(description:"Gateway idle deadline elapsed")
        DispatchQueue.global().asyncAfter(deadline:.now()+21) {backgroundElapsed.fulfill()}
        wait(for:[backgroundElapsed],timeout:25)
        _ = try fixture("/online")
        let resumed=Date();app.activate()
        let afterLong=try fixture("/wait-status?after=\(beforeLong["status"] as! Int)")
        XCTAssertGreaterThan(afterLong["status"] as! Int,beforeLong["status"] as! Int)
        XCTAssertLessThan(Date().timeIntervalSince(resumed),8,"Long background resume must not wait for the old transport")
        XCTAssertGreaterThan(afterLong["tls"] as! Int,beforeLong["tls"] as! Int)
        let editor = app.textViews["归档内容"];editor.tap();editor.typeText("Mobile fixture unique note")
        app.buttons["保存到知识库"].tap()
        let empty = NSPredicate(format:"value == ''");expectation(for:empty,evaluatedWith:editor);waitForExpectations(timeout:20)
        let receipt=app.buttons.matching(NSPredicate(format:"identifier BEGINSWITH 'capture-receipt-' AND label CONTAINS 'Mobile fixture unique note'")).firstMatch
        XCTAssertTrue(receipt.waitForExistence(timeout:10))
        XCTAssertTrue(receipt.label.contains("已归档"))
        app.tabBars.buttons["检索"].tap()
        XCTAssertEqual(try fixture("/count")["count"] as? Int,2)
        let row = app.buttons.containing(NSPredicate(format:"label CONTAINS 'Mobile fixture unique note'")).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout:20),app.debugDescription)
        let listsBefore=try fixture("/connections")["items"] as! Int
        app.tabBars.buttons["归档"].tap();app.tabBars.buttons["检索"].tap()
        XCTAssertTrue(row.exists)
        XCTAssertEqual(try fixture("/connections")["items"] as? Int,listsBefore,"A fresh cached list must not refetch on every tab switch")
        _ = try fixture("/hold-items")
        app.buttons["搜索资料"].tap()
        XCTAssertTrue(app.staticTexts["正在后台更新资料…"].waitForExistence(timeout:5))
        XCTAssertTrue(row.exists,"Refreshing must keep the cached results visible")
        XCTAssertTrue(app.buttons["搜索资料"].isEnabled,"List refresh must not lock the whole screen")
        _ = try fixture("/offline");_ = try fixture("/release-items")
        XCTAssertTrue(app.staticTexts["更新未完成，继续显示上次的资料"].waitForExistence(timeout:20))
        XCTAssertTrue(row.exists)
        app.terminate();app.launch();app.tabBars.buttons["检索"].tap()
        XCTAssertTrue(row.waitForExistence(timeout:3),"The list cache must survive a process restart while offline")
        _ = try fixture("/online")
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label BEGINSWITH '已连接'")).firstMatch.waitForExistence(timeout:20))
        _ = try fixture("/prepare-detail")
        row.tap()
        XCTAssertTrue(app.navigationBars["资料详情"].waitForExistence(timeout:10))
        let original=app.buttons["打开原件 · fixture.txt"]
        XCTAssertTrue(original.waitForExistence(timeout:10));XCTAssertTrue(original.isHittable,"Original file access must appear before the long summary")
        XCTAssertTrue(app.buttons["打开原链接"].isHittable || app.links["打开原链接"].isHittable)
        XCTAssertFalse(app.buttons.containing(NSPredicate(format:"label BEGINSWITH '查看图片'")).firstMatch.exists)
        XCTAssertTrue(app.images["图片预览 · fixture.png"].waitForExistence(timeout:10),"Image previews must appear without a tap")
        let filesBefore=try fixture("/connections")["files"] as! Int
        original.tap()
        XCTAssertTrue(app.buttons["关闭"].waitForExistence(timeout:10))
        XCTAssertTrue(app.navigationBars["完整原件"].exists)
        app.buttons["关闭"].tap()
        let filesAfter=try fixture("/connections")["files"] as! Int
        XCTAssertEqual(filesAfter,filesBefore+1)
        original.tap()
        XCTAssertTrue(app.buttons["关闭"].waitForExistence(timeout:3))
        app.buttons["关闭"].tap()
        XCTAssertEqual(try fixture("/connections")["files"] as? Int,filesAfter,"Reopening a completed original must use the protected phone cache")
        _ = try fixture("/hold-files")
        app.buttons["打开原件 · slow.txt"].tap()
        XCTAssertTrue(app.buttons["取消下载"].waitForExistence(timeout:5))
        app.buttons["取消下载"].tap()
        let cancelled=NSPredicate(format:"enabled == true")
        expectation(for:cancelled,evaluatedWith:app.buttons["保存标题"]);waitForExpectations(timeout:5)
        _ = try fixture("/release-files")
        let details=XCTAttachment(screenshot:app.screenshot());details.name="Phone details top actions";details.lifetime = .keepAlways;add(details)
        let title=app.textFields["detail-title"].exists ? app.textFields["detail-title"] : app.textViews["detail-title"]
        title.coordinate(withNormalizedOffset:CGVector(dx:0.95,dy:0.5)).tap();title.typeText(String(repeating:XCUIKeyboardKey.delete.rawValue,count:40))
        title.typeText("Edited mobile fixture title")
        app.buttons["保存标题"].tap()
        XCTAssertTrue(app.staticTexts["标题已保存"].waitForExistence(timeout:15))
        for tag in ["Phone","Review"] {
            app.buttons["添加标签"].tap()
            let alert=app.alerts["添加标签"];XCTAssertTrue(alert.waitForExistence(timeout:3))
            alert.textFields.firstMatch.tap();alert.textFields.firstMatch.typeText(tag);alert.buttons["添加"].tap()
            XCTAssertTrue(app.staticTexts["tag-chip-"+tag].waitForExistence(timeout:10))
        }
        app.buttons["tag-remove-Phone"].tap()
        XCTAssertTrue(app.alerts["删除标签？"].waitForExistence(timeout:3))
        app.alerts["删除标签？"].buttons["取消"].tap()
        XCTAssertTrue(app.staticTexts["tag-chip-Phone"].exists,"Cancel must keep the tag")
        XCTAssertEqual(try fixture("/metadata")["tags"] as? [String],["Phone","Review"])
        app.buttons["tag-remove-Phone"].tap()
        app.alerts["删除标签？"].buttons["删除标签"].tap()
        XCTAssertTrue(app.staticTexts["标签已删除"].waitForExistence(timeout:10))
        XCTAssertFalse(app.staticTexts["tag-chip-Phone"].exists)
        XCTAssertEqual(try fixture("/metadata")["tags"] as? [String],["Review"])
        app.navigationBars.buttons.firstMatch.tap()
        let search = app.textFields["搜索资料或输入问题"];search.tap();search.typeText("fixture")
        app.buttons["问知识库"].tap()
        let allow = app.buttons["同意并允许向此服务发送"]
        XCTAssertTrue(allow.waitForExistence(timeout:10))
        XCTAssertFalse(app.staticTexts["Synthetic fixture answer [1]"].exists)
        allow.tap()
        XCTAssertTrue(app.buttons["撤回授权"].waitForExistence(timeout:10))
        app.buttons["关闭"].tap()
        app.buttons["问知识库"].tap()
        XCTAssertTrue(app.staticTexts["Synthetic fixture answer [1]"].waitForExistence(timeout:20))
        _ = try fixture("/offline")
        app.tabBars.buttons["归档"].tap()
        XCTAssertTrue(app.buttons["暂存，连接后发送"].waitForExistence(timeout:20),app.debugDescription)
        editor.tap();editor.typeText("Offline fixture note");app.buttons["完成"].tap()
        app.buttons["暂存，连接后发送"].tap()
        let offlineDraft=app.staticTexts.matching(NSPredicate(format:"identifier BEGINSWITH 'capture-outbox-' AND label == 'Offline fixture note'")).firstMatch
        func showOfflineDraft() {
            for _ in 0..<3 where !offlineDraft.exists { app.swipeUp() }
            XCTAssertTrue(offlineDraft.waitForExistence(timeout:5),app.debugDescription)
        }
        showOfflineDraft()
        app.terminate();app.launch();showOfflineDraft()
        app.swipeDown() // Bring the connection banner back into the visible list.
        // Leave an offline connection attempt in flight, then suspend. Its
        // late completion must not block or overwrite the foreground attempt.
        XCUIDevice.shared.press(.home)
        let attemptExpired=expectation(description:"Offline attempt suspended")
        DispatchQueue.global().asyncAfter(deadline:.now()+21) {attemptExpired.fulfill()}
        wait(for:[attemptExpired],timeout:25)
        _ = try fixture("/online")
        let offlineResume=Date();app.activate()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label BEGINSWITH '已连接'")).firstMatch.waitForExistence(timeout:8),app.debugDescription)
        XCTAssertLessThan(Date().timeIntervalSince(offlineResume),10)
        app.tabBars.buttons["连接"].tap();app.buttons["重新连接"].tap()
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label BEGINSWITH '已连接'")).firstMatch.waitForExistence(timeout:20))
        app.tabBars.buttons["归档"].tap()
        let offlineReceipt=app.buttons.matching(NSPredicate(format:"identifier BEGINSWITH 'capture-receipt-' AND label CONTAINS 'Offline fixture note'")).firstMatch
        for _ in 0..<3 where !offlineReceipt.exists { app.swipeUp() }
        XCTAssertTrue(offlineReceipt.waitForExistence(timeout:20))
        XCTAssertEqual(try fixture("/count")["count"] as? Int,3)
        let screenshot = XCTAttachment(screenshot:app.screenshot());screenshot.name = "Paired iPhone capture";screenshot.lifetime = .keepAlways;add(screenshot)
    }
    @MainActor func testUploadPhotoToExistingRecord() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        clearSavedComputers(app)
        let pair = try fixture("/pair.json")
        app.open(URL(string:try XCTUnwrap(pair["url"] as? String))!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let search = app.tabBars.buttons["检索"]
        XCTAssertTrue(search.waitForExistence(timeout:20))
        search.tap()
        let record = app.buttons.containing(NSPredicate(format:"label CONTAINS 'Reference fixture'")).firstMatch
        XCTAssertTrue(record.waitForExistence(timeout:10))
        record.tap()
        let photo = app.buttons["照片"]
        XCTAssertTrue(photo.waitForExistence(timeout:8))
        for _ in 0..<6 where !photo.isHittable { app.swipeUp() }
        _ = try fixture("/prepare-multiple-photos")
        photo.tap()
        let image = app.images.matching(NSPredicate(format:"identifier == 'PXGGridLayout-Info' OR label BEGINSWITH 'Photo,'")).firstMatch
        XCTAssertTrue(image.waitForExistence(timeout:8))
        image.coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0.5)).tap()
        let add = app.buttons["添加到这份资料"]
        XCTAssertTrue(add.waitForExistence(timeout:8))
        app.navigationBars.buttons.element(boundBy:0).tap()
        record.tap()
        XCTAssertTrue(add.waitForExistence(timeout:8))
        _ = try fixture("/hold-append")
        defer { _ = try? fixture("/release-append") }
        add.tap()
        XCTAssertTrue(app.staticTexts["附件已发出，等待电脑保存…"].waitForExistence(timeout:10),app.debugDescription)
        app.navigationBars.buttons.element(boundBy:0).tap()
        app.tabBars.buttons["归档"].tap()
        search.tap()
        record.tap()
        XCTAssertTrue(app.staticTexts["附件已发出，等待电脑保存…"].waitForExistence(timeout:8))
        XCTAssertFalse(add.exists)
        XCTAssertEqual(try fixture("/append-requests")["calls"] as? Int,1)
        _ = try fixture("/release-append")
        XCTAssertTrue(app.staticTexts["Fixture response lost after save"].waitForExistence(timeout:10))
        app.navigationBars.buttons.element(boundBy:0).tap()
        record.tap()
        XCTAssertTrue(add.waitForExistence(timeout:8))
        add.tap()
        XCTAssertTrue(app.staticTexts["附件已添加"].waitForExistence(timeout:10),app.debugDescription)
        XCTAssertEqual(app.buttons.matching(NSPredicate(format:"label == '打开原件 · Photo.png'")).count,1)
        let attempts = try fixture("/append-requests")
        XCTAssertEqual(attempts["calls"] as? Int,2)
        XCTAssertEqual(attempts["distinct"] as? Int,1)
    }

    @MainActor func testViewfinderStripAtAttachmentLimit() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments.append("-fixture-camera")
        app.launch()
        clearSavedComputers(app)
        let pair = try fixture("/pair.json")
        app.open(URL(string:try XCTUnwrap(pair["url"] as? String))!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let camera = app.buttons["capture-camera"]
        XCTAssertTrue(camera.waitForExistence(timeout:20))
        let note = app.textViews["归档内容"]
        note.tap()
        note.typeText("Camera naming fixture")
        app.buttons["完成"].tap()
        camera.tap()
        let shutter = app.buttons["camera-shutter"]
        let done = app.buttons["camera-done"]
        shutter.tap()
        let first = app.buttons["camera-thumbnail-1"]
        first.tap()
        app.buttons["camera-preview-close"].tap()
        XCTAssertTrue(first.isHittable)
        first.tap()
        app.buttons["camera-preview-remove"].tap()
        XCTAssertFalse(first.exists)
        XCTAssertTrue(shutter.isEnabled)
        for i in 1...8 {
            shutter.tap()
            let newest = app.buttons["camera-thumbnail-\(i)"]
            XCTAssertTrue(newest.waitForExistence(timeout:3))
            XCTAssertTrue(newest.isHittable,"Photo \(i) outside the strip")
        }
        XCTAssertFalse(shutter.isEnabled)
        app.buttons["camera-thumbnail-8"].swipeRight()
        XCTAssertTrue(first.isHittable)
        first.press(forDuration:0.8,thenDragTo:app.buttons["camera-thumbnail-3"])
        done.tap()
        app.buttons["camera-review-2"].tap()
        XCTAssertTrue(app.navigationBars["2 / 8"].waitForExistence(timeout:5))
        app.swipeRight()
        XCTAssertTrue(app.navigationBars["1 / 8"].waitForExistence(timeout:5))
        app.buttons["camera-preview-remove"].tap()
        let resume = app.buttons["继续拍摄"]
        if !resume.isHittable {app.swipeUp()}
        resume.tap()
        XCTAssertTrue(app.buttons["camera-thumbnail-7"].isHittable)
        XCTAssertFalse(app.buttons["camera-thumbnail-8"].exists)
        shutter.tap()
        XCTAssertTrue(app.buttons["camera-thumbnail-8"].isHittable)
        XCTAssertFalse(shutter.isEnabled)
        done.tap()
        let add = app.buttons["加入草稿"]
        if !add.isHittable {app.swipeUp()}
        add.tap()
        XCTAssertFalse(camera.isEnabled)
        let save = app.buttons["保存到知识库"]
        for _ in 0..<4 where !save.isHittable {app.swipeUp()}
        XCTAssertEqual(app.switches["capture-rename-photos"].value as? String,"1")
        save.tap()
        let receipt = app.buttons.matching(NSPredicate(format:"identifier BEGINSWITH 'capture-receipt-' AND label CONTAINS 'Camera naming fixture'")).firstMatch
        for _ in 0..<3 where !receipt.exists {app.swipeUp()}
        XCTAssertTrue(receipt.waitForExistence(timeout:15))
        let batch = try fixture("/camera-batch-names")
        XCTAssertEqual((batch["sizes"] as? [[Int]])?.first, [4032,3024])
        XCTAssertEqual(batch["shots"] as? [Int], [4,2,5,6,7,8,9,10])
        XCTAssertEqual(batch["names"] as? [String], (1...8).map { String(format:"Camera naming fixture-%02d.jpg",$0) })
    }

    @MainActor func testCompanyModeRelayVisibility() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages","(zh-Hans)","-AppleLocale","zh_CN"]
        app.launch()
        clearSavedComputers(app)
        defer { _ = try? fixture("/normal-status") }
        let pair = try fixture("/pair.json")
        app.open(URL(string:try XCTUnwrap(pair["url"] as? String))!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let tab = app.tabBars.buttons["连接"]
        XCTAssertTrue(tab.waitForExistence(timeout:20))
        tab.tap()
        let relay = app.buttons["下载中继"]
        XCTAssertTrue(relay.waitForExistence(timeout:10))
        _ = try fixture("/restricted-status")
        app.buttons["重新连接"].tap()
        let notice = app.staticTexts["公司模式已停用远程连接和下载中继。"]
        XCTAssertTrue(notice.waitForExistence(timeout:10))
        XCTAssertFalse(relay.exists)
        _ = try fixture("/normal-status")
        app.buttons["重新连接"].tap()
        XCTAssertTrue(relay.waitForExistence(timeout:10))
        XCTAssertFalse(notice.exists)
    }

    @MainActor func testAutomaticDownloadRoute() throws {
        guard try fixture("/connections")["relay"] as? String != nil else { throw XCTSkip("Needs Tailscale fixture") }
        continueAfterFailure=false
        let name=try XCTUnwrap(fixture("/prepare-original-export")["name"] as? String)
        let app=XCUIApplication()
        app.launchArguments += ["-AppleLanguages","(zh-Hans)","-AppleLocale","zh_CN"]
        app.launch()
        clearSavedComputers(app)
        _ = try fixture("/reset-export-downloads")
        let pair=try fixture("/pair.json")
        app.open(URL(string:try XCTUnwrap(pair["url"] as? String))!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let search=app.tabBars.buttons["检索"]
        XCTAssertTrue(search.waitForExistence(timeout:20))
        search.tap()
        let reference=app.buttons.containing(NSPredicate(format:"label CONTAINS 'Reference fixture'")).firstMatch
        XCTAssertTrue(reference.waitForExistence(timeout:10))
        reference.tap()
        let original=app.buttons["打开原件 · "+name+".png"]
        XCTAssertTrue(original.waitForExistence(timeout:10))
        let before=try fixture("/connections")
        original.tap()
        XCTAssertTrue(app.buttons["original-save-photo"].waitForExistence(timeout:20))
        let after=try fixture("/connections")
        XCTAssertGreaterThanOrEqual(after["probes"] as? Int ?? 0,(before["probes"] as? Int ?? 0)+2)
        XCTAssertEqual(after["relayed_originals"] as? Int,(before["relayed_originals"] as? Int ?? 0)+1)
        XCTAssertEqual(try fixture("/verify-original-cache")["complete"] as? Bool,true)
    }

    @MainActor func testInterruptedOriginalDownload() throws {
        continueAfterFailure = false
        let name = try XCTUnwrap(fixture("/prepare-original-export")["name"] as? String)
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages","(zh-Hans)","-AppleLocale","zh_CN"]
        app.launch()
        clearSavedComputers(app)
        XCTAssertEqual(try fixture("/reset-export-downloads")["ok"] as? Bool,true)
        let pair = try fixture("/pair.json")
        app.open(URL(string:try XCTUnwrap(pair["url"] as? String))!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let search = app.tabBars.buttons["检索"]
        XCTAssertTrue(search.waitForExistence(timeout:20))
        let relay = try fixture("/connections")["relay"] as? String
        if let relay {
            app.tabBars.buttons["连接"].tap()
            let settings = app.buttons["下载中继"]
            if !settings.isHittable { app.swipeUp() }
            settings.tap()
            let address = app.textFields["100.x.x.x:port"]
            address.tap()
            address.typeText(relay)
            app.buttons["relay-save"].tap()
        }
        search.tap()
        let reference = app.buttons.containing(NSPredicate(format:"label CONTAINS 'Reference fixture'")).firstMatch
        XCTAssertTrue(reference.waitForExistence(timeout:10))
        reference.tap()

        let original = app.buttons["打开原件 · "+name+".png"]
        XCTAssertTrue(original.waitForExistence(timeout:10))
        XCTAssertTrue(app.images["图片预览 · "+name+".png"].waitForExistence(timeout:10))
        let initial = try fixture("/connections")
        app.images["图片预览 · "+name+".png"].tap()
        let canvas = app.scrollViews["preview-canvas"]
        XCTAssertTrue(canvas.waitForExistence(timeout:5))
        canvas.pinch(withScale:2.5,velocity:2)
        XCTAssertTrue(try XCTUnwrap(canvas.value as? String) != "100%")
        canvas.swipeLeft()
        canvas.doubleTap()
        XCTAssertEqual(canvas.value as? String,"100%")
        canvas.doubleTap()
        XCTAssertTrue(try XCTUnwrap(canvas.value as? String) != "100%")
        app.buttons["preview-close"].tap()
        app.images["图片预览 · "+name+".png"].tap()
        XCTAssertTrue(canvas.waitForExistence(timeout:5))
        XCTAssertEqual(canvas.value as? String,"100%")
        app.buttons["preview-close"].tap()
        XCTAssertEqual(try fixture("/verify-original-cache")["complete"] as? Bool,true)
        XCTAssertEqual(try fixture("/truncate-original-cache")["complete"] as? Bool,false)
        _ = try fixture("/reject-next-tls")
        app.buttons["打开原件 · "+name+".txt"].tap()
        XCTAssertTrue(app.buttons["original-save-files"].waitForExistence(timeout:15),app.debugDescription)
        XCTAssertEqual(try fixture("/connections")["rejected_tls"] as? Int,(initial["rejected_tls"] as? Int ?? 0)+1)
        app.buttons["关闭"].tap()
        let before = initial["interrupted"] as? Int ?? 0
        _ = try fixture("/interrupt-original")
        original.tap()
        let save = app.buttons["original-save-photo"]
        XCTAssertTrue(save.waitForExistence(timeout:20),app.debugDescription)
        XCTAssertEqual(try fixture("/connections")["interrupted"] as? Int,before+1)
        XCTAssertEqual(try fixture("/connections")["resumed"] as? Int,(initial["resumed"] as? Int ?? 0)+1)
        XCTAssertEqual(try fixture("/verify-original-cache")["complete"] as? Bool,true)
        let final = try fixture("/connections")
        XCTAssertGreaterThanOrEqual(final["direct_originals"] as? Int ?? 0,(initial["direct_originals"] as? Int ?? 0)+2)
        let requests = final["files"] as? Int
        app.buttons["关闭"].tap()
        original.tap()
        XCTAssertTrue(save.waitForExistence(timeout:5))
        XCTAssertEqual(try fixture("/connections")["files"] as? Int,requests)
        app.buttons["关闭"].tap()
        XCTAssertEqual(try fixture("/truncate-original-cache")["complete"] as? Bool,false)
        original.tap()
        XCTAssertTrue(save.waitForExistence(timeout:10))
        if relay != nil {
            let recovered = try fixture("/connections")
            XCTAssertGreaterThanOrEqual(final["relayed_originals"] as? Int ?? 0,(initial["relayed_originals"] as? Int ?? 0)+1)
            XCTAssertEqual(recovered["relayed_originals"] as? Int,(final["relayed_originals"] as? Int ?? 0)+1)
        }
        XCTAssertEqual(try fixture("/verify-original-cache")["complete"] as? Bool,true)
    }

    @MainActor func testSaveOriginalAttachmentToFilesAndPhotos() throws {
        continueAfterFailure = false
        let initialCount = try XCTUnwrap(fixture("/count")["count"] as? Int)
        let name = try XCTUnwrap(fixture("/prepare-original-export")["name"] as? String)
        let app = XCUIApplication()
        app.launchArguments.append("-fixture-camera")
        app.launch()
        clearSavedComputers(app)
        let pair = try fixture("/pair.json")
        app.open(URL(string:try XCTUnwrap(pair["url"] as? String))!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let search = app.tabBars.buttons["检索"]
        XCTAssertTrue(search.waitForExistence(timeout:20))
        search.tap()
        let reference = app.buttons.containing(NSPredicate(format:"label CONTAINS 'Reference fixture'")).firstMatch
        XCTAssertTrue(reference.waitForExistence(timeout:10))
        reference.tap()

        let document = app.buttons["打开原件 · "+name+".txt"]
        XCTAssertTrue(document.waitForExistence(timeout:10))
        document.tap()
        let saveFile = app.buttons["original-save-files"]
        XCTAssertTrue(saveFile.waitForExistence(timeout:10))
        XCTAssertFalse(app.buttons["original-save-photo"].exists)
        saveFile.tap()
        let save = app.buttons["Save"].firstMatch
        XCTAssertTrue(save.waitForExistence(timeout:10),app.debugDescription)
        save.tap()
        let fileSaved = app.staticTexts["原件已存储到文件。"]
        XCTAssertTrue(fileSaved.waitForExistence(timeout:10),app.debugDescription)
        app.buttons["关闭"].tap()

        app.buttons["打开原件 · "+name+".png"].tap()
        let savePhoto = app.buttons["original-save-photo"]
        XCTAssertTrue(savePhoto.waitForExistence(timeout:10))
        savePhoto.tap()
        let photoSaved = app.staticTexts["原图已保存到照片。"]
        XCTAssertTrue(photoSaved.waitForExistence(timeout:10),app.debugDescription)
        app.buttons["关闭"].tap()
        app.buttons["打开原件 · "+name+".png"].tap()
        XCTAssertTrue(savePhoto.waitForExistence(timeout:10))
        savePhoto.tap()
        let duplicate = app.alerts["这张原图已保存过"]
        XCTAssertTrue(duplicate.waitForExistence(timeout:10))
        duplicate.buttons["取消"].tap()
        XCTAssertFalse(photoSaved.exists)

        app.buttons["关闭"].tap()
        app.tabBars.buttons["归档"].tap()
        let capture = app.buttons["保存到知识库"]
        XCTAssertFalse(capture.isEnabled)
        app.buttons["添加文件"].tap()
        let exported = app.staticTexts.matching(
            NSPredicate(format:"label == %@ OR label BEGINSWITH %@",name,name+".txt")
        ).firstMatch
        XCTAssertTrue(exported.waitForExistence(timeout:10),app.debugDescription)
        // In the Files grid the name is below the selectable thumbnail.
        exported.coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0)).withOffset(
            CGVector(dx:0,dy:-40)
        ).tap()
        let ready = expectation(for:NSPredicate(format:"enabled == true"),evaluatedWith:capture)
        wait(for:[ready],timeout:8)
        _ = try fixture("/hold-ingest")
        capture.tap()
        app.swipeUp()
        XCTAssertTrue(app.staticTexts["电脑已收齐，正在处理…"].waitForExistence(timeout:10),app.debugDescription)
        _ = try fixture("/release-ingest")
        XCTAssertTrue(app.staticTexts["Fixture upload rejected once"].waitForExistence(timeout:10))
        let retry=app.buttons.matching(NSPredicate(format:"identifier BEGINSWITH 'capture-retry-'")).firstMatch
        XCTAssertTrue(retry.waitForExistence(timeout:5),app.debugDescription)
        XCTAssertTrue(retry.isEnabled)
        retry.tap()
        let receipt = app.buttons.matching(NSPredicate(
            format:"identifier BEGINSWITH 'capture-receipt-' AND label CONTAINS %@",name
        )).firstMatch
        XCTAssertTrue(receipt.waitForExistence(timeout:15),app.debugDescription)
        XCTAssertEqual(try fixture("/count")["count"] as? Int,initialCount+1)

        _ = try fixture("/prepare-multiple-photos")
        let choosePhotos = app.buttons["添加截图或照片"]
        let photoGrid = app.images.matching(NSPredicate(
            format:"identifier == %@ OR label BEGINSWITH %@","PXGGridLayout-Info","Photo,"
        ))
        if !choosePhotos.isHittable { app.swipeDown() }
        choosePhotos.tap()
        XCTAssertTrue(photoGrid.element(boundBy:2).waitForExistence(timeout:10),app.debugDescription)
        for index in 0...1 {
            photoGrid.element(boundBy:index).coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0.5)).tap()
        }
        app.buttons["Add"].firstMatch.tap()
        let photoReady = expectation(for:NSPredicate(format:"enabled == true"),evaluatedWith:capture)
        wait(for:[photoReady],timeout:8)
        XCTAssertTrue(app.staticTexts["Photo-2.png"].exists,app.debugDescription)
        choosePhotos.tap()
        let nextPhoto = photoGrid.element(boundBy:2)
        XCTAssertTrue(nextPhoto.waitForExistence(timeout:10))
        // Dismissing the system privacy tip moves the grid while XCUITest is tapping.
        // Leave it in place, just as for the first selection.
        nextPhoto.coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0.5)).tap()
        let confirmPhotos = app.buttons["Add"].firstMatch
        XCTAssertTrue(confirmPhotos.wait(for: \.isHittable, toEqual:true, timeout:5))
        confirmPhotos.tap()
        XCTAssertTrue(app.staticTexts["Photo-3.png"].waitForExistence(timeout:10),app.debugDescription)
        XCTAssertTrue(app.staticTexts["Photo-2.png"].exists)
        let camera = app.buttons["capture-camera"]
        if !camera.isHittable { app.swipeDown() }
        camera.tap()
        let shutter = app.buttons["camera-shutter"]
        XCTAssertTrue(shutter.waitForExistence(timeout:5))
        XCTAssertFalse(app.buttons["camera-thumbnail-1"].exists)
        shutter.tap()
        XCTAssertTrue(app.buttons["camera-thumbnail-1"].waitForExistence(timeout:3))
        XCTAssertTrue(shutter.isHittable)
        shutter.tap()
        XCTAssertTrue(app.buttons["camera-thumbnail-2"].waitForExistence(timeout:3))
        XCTAssertTrue(app.buttons["camera-thumbnail-1"].exists)
        app.buttons["camera-done"].tap()
        app.buttons["加入草稿"].tap()
        let cameraFiles = app.staticTexts.matching(NSPredicate(format:"label BEGINSWITH 'Camera-'"))
        XCTAssertEqual(cameraFiles.count,2)
        camera.tap()
        shutter.tap()
        app.buttons["camera-done"].tap()
        app.buttons["取消"].tap()
        XCTAssertEqual(cameraFiles.count,2)
        let rename = app.switches["capture-rename-photos"]
        for _ in 0..<3 where !rename.isHittable { app.swipeUp() }
        XCTAssertEqual(rename.value as? String,"1")
        rename.switches.firstMatch.exists ? rename.switches.firstMatch.tap() : rename.tap()
        XCTAssertEqual(rename.value as? String,"0")
        if !capture.isHittable { app.swipeUp() }
        capture.tap()
        let photoReceipt = app.buttons.matching(NSPredicate(
            format:"identifier BEGINSWITH 'capture-receipt-' AND label CONTAINS 'Photo.'"
        )).firstMatch
        XCTAssertTrue(photoReceipt.waitForExistence(timeout:15),app.debugDescription)
        XCTAssertEqual(try fixture("/count")["count"] as? Int,initialCount+2)
        photoReceipt.tap()
        XCTAssertTrue(app.buttons["打开原件 · Photo-3.png"].waitForExistence(timeout:10))
        let savedShots = app.buttons.matching(NSPredicate(format:"label BEGINSWITH '打开原件 · Camera-'"))
        for _ in 0..<4 where savedShots.count < 2 { app.swipeUp() }
        XCTAssertEqual(savedShots.count,2,app.debugDescription)
    }

    @MainActor func testChatCameraBatch() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments.append("-fixture-camera")
        app.launch()
        clearSavedComputers(app)
        let pair = try fixture("/pair.json")
        app.open(URL(string:pair["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let chat = app.tabBars.buttons["聊天"]
        XCTAssertTrue(chat.waitForExistence(timeout:20))
        chat.tap()
        XCTAssertTrue(app.staticTexts["Desktop context fixture"].waitForExistence(timeout:15))
        let input = app.textViews["chat-input"]
        input.tap()
        input.typeText("Garden notes")
        let shutter = app.buttons["camera-shutter"]
        func openCamera() {
            app.buttons["chat-add-attachment"].tap()
            app.buttons["拍照"].tap()
            XCTAssertTrue(shutter.waitForExistence(timeout:5))
        }
        openCamera()
        for index in 1...2 {
            shutter.tap()
            XCTAssertTrue(app.buttons["camera-thumbnail-\(index)"].waitForExistence(timeout:5))
        }
        app.buttons["camera-thumbnail-1"].tap()
        XCTAssertTrue(app.navigationBars["1 / 2"].waitForExistence(timeout:5))
        app.swipeLeft()
        XCTAssertTrue(app.navigationBars["2 / 2"].waitForExistence(timeout:5))
        app.swipeRight()
        XCTAssertTrue(app.navigationBars["1 / 2"].waitForExistence(timeout:5))
        app.buttons["camera-preview-close"].tap()
        app.buttons["camera-done"].tap()
        app.buttons["加入草稿"].tap()
        XCTAssertTrue(app.staticTexts["Photo-2.jpg"].waitForExistence(timeout:5))
        XCTAssertTrue(app.staticTexts["Photo.jpg"].exists)
        openCamera()
        shutter.tap()
        app.buttons["camera-done"].tap()
        app.buttons["取消"].tap()
        XCTAssertTrue(app.staticTexts["Photo-2.jpg"].waitForExistence(timeout:5))
        XCTAssertFalse(app.staticTexts["Photo-3.jpg"].exists)
        XCTAssertEqual(input.value as? String,"Garden notes")
        openCamera()
        shutter.tap()
        app.buttons["camera-done"].tap()
        app.buttons["加入草稿"].tap()
        XCTAssertTrue(app.staticTexts["Photo-3.jpg"].waitForExistence(timeout:5))
        XCTAssertTrue(app.buttons["chat-send"].isEnabled)
    }

    @MainActor func testFirstChatCanStartFromComposer() throws {
        continueAfterFailure=false
        let app=XCUIApplication();app.launch();clearSavedComputers(app)
        _ = try fixture("/empty-chats")
        defer {_ = try? fixture("/restore-chats")}
        let pair=try fixture("/pair.json");app.open(URL(string:pair["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        let chat=app.tabBars.buttons["聊天"]
        XCTAssertTrue(chat.waitForExistence(timeout:20));chat.tap()
        XCTAssertTrue(app.staticTexts["发一条消息开始聊天"].waitForExistence(timeout:10))
        let input=app.textViews["chat-input"]
        XCTAssertTrue(input.isEnabled);XCTAssertGreaterThanOrEqual(input.frame.height,55)
        input.tap();input.typeText("First mobile conversation")
        let keyboard = app.keyboards.firstMatch
        let dismissKeyboard = app.buttons["chat-dismiss-keyboard"]
        XCTAssertTrue(keyboard.waitForExistence(timeout:5))
        XCTAssertTrue(dismissKeyboard.waitForExistence(timeout:5))
        dismissKeyboard.tap()
        XCTAssertTrue(keyboard.waitForNonExistence(timeout:5))
        XCTAssertEqual(input.value as? String,"First mobile conversation")
        input.tap()
        XCTAssertTrue(keyboard.waitForExistence(timeout:5))
        let send=app.buttons["chat-send"];send.tap()
        let allow=app.buttons["同意并允许向此服务发送"]
        XCTAssertTrue(allow.waitForExistence(timeout:10))
        XCTAssertEqual(try fixture("/chat-count")["count"] as? Int,0)
        allow.tap()
        XCTAssertTrue(app.buttons["撤回授权"].waitForExistence(timeout:10))
        app.buttons["关闭"].tap()
        send.tap()
        XCTAssertTrue(app.staticTexts["Synthetic fixture answer [1]"].waitForExistence(timeout:20))
        XCTAssertEqual(try fixture("/chat-count")["count"] as? Int,1)
        let evidence=app.buttons["本次使用的资料"]
        XCTAssertTrue(evidence.waitForExistence(timeout:5),app.debugDescription)
        evidence.tap()
        XCTAssertTrue(app.staticTexts["Reference fixture body"].waitForExistence(timeout:5))
        evidence.tap()
        input.tap()
        XCTAssertFalse(send.isEnabled)
        XCTAssertTrue(dismissKeyboard.waitForExistence(timeout:5))
        dismissKeyboard.tap()
        XCTAssertTrue(keyboard.waitForNonExistence(timeout:5))
        let addAttachment=app.buttons["chat-add-attachment"]
        XCTAssertTrue(addAttachment.isEnabled)
        addAttachment.tap()
        XCTAssertTrue(app.buttons["截图或照片"].waitForExistence(timeout:5))
        XCTAssertTrue(app.buttons["文件"].exists)
        XCTAssertTrue(app.buttons["拍照"].exists)
        _ = try fixture("/prepare-multiple-photos")
        app.buttons["截图或照片"].tap()
        let thumbnails = app.images.matching(NSPredicate(
            format:"identifier == %@ OR label BEGINSWITH %@","PXGGridLayout-Info","Photo,"
        ))
        XCTAssertTrue(thumbnails.element(boundBy:1).waitForExistence(timeout:10))
        for index in 0...1 {
            thumbnails.element(boundBy:index).coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0.5)).tap()
        }
        app.buttons["Add"].firstMatch.tap()
        XCTAssertTrue(app.staticTexts["Photo-2.png"].waitForExistence(timeout:10))
        XCTAssertTrue(send.isEnabled)
    }
    @MainActor func testSharedDesktopChatAndOfflineRecovery() throws {
        continueAfterFailure=false
        let app=XCUIApplication();app.launch();clearSavedComputers(app)
        if app.buttons["扫描 Mac 配对码"].exists {
            let pair=try fixture("/pair.json");app.open(URL(string:pair["url"] as! String)!)
            XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
            _ = try fixture("/approve")
            XCTAssertTrue(app.tabBars.buttons["聊天"].waitForExistence(timeout:20))
        }
        app.tabBars.buttons["聊天"].tap()
        XCTAssertTrue(app.staticTexts["Desktop context fixture"].waitForExistence(timeout:15))
        let input=app.textFields["chat-input"].exists ? app.textFields["chat-input"]:app.textViews["chat-input"]
        input.tap();input.typeText("Mobile shared question");app.buttons["chat-send"].tap()
        let allow = app.buttons["同意并允许向此服务发送"]
        XCTAssertTrue(allow.waitForExistence(timeout:10))
        XCTAssertEqual(try fixture("/chat-inspect")["phone_count"] as? Int,0)
        allow.tap()
        XCTAssertTrue(app.buttons["撤回授权"].waitForExistence(timeout:10))
        app.buttons["关闭"].tap()
        app.buttons["chat-send"].tap()
        XCTAssertTrue(app.staticTexts["Shared phone reply"].waitForExistence(timeout:15),app.debugDescription)
        XCTAssertEqual(try fixture("/chat-inspect")["phone_count"] as? Int,1)
        _ = try fixture("/desktop-chat-append")
        XCTAssertTrue(app.staticTexts["Desktop updated reply"].waitForExistence(timeout:15))
        _ = try fixture("/offline")
        app.terminate();app.launch();app.tabBars.buttons["聊天"].tap()
        XCTAssertTrue(app.staticTexts["Desktop updated reply"].waitForExistence(timeout:3),"Offline history must be available without connecting")
        let offlineInput=app.textFields["chat-input"].exists ? app.textFields["chat-input"]:app.textViews["chat-input"]
        offlineInput.tap();offlineInput.typeText("Offline shared follow-up");app.buttons["chat-send"].tap()
        XCTAssertTrue(app.staticTexts["待发送 · 连接后由电脑处理"].waitForExistence(timeout:5))
        app.terminate();app.launch();app.tabBars.buttons["聊天"].tap()
        XCTAssertTrue(app.staticTexts["Offline shared follow-up"].waitForExistence(timeout:3))
        _ = try fixture("/online")
        XCTAssertTrue(app.staticTexts["Offline shared answer"].waitForExistence(timeout:30),app.debugDescription)
        XCTAssertEqual(try fixture("/chat-inspect")["offline_count"] as? Int,1)
        let backgroundInput=app.textFields["chat-input"].exists ? app.textFields["chat-input"]:app.textViews["chat-input"]
        backgroundInput.tap();backgroundInput.typeText("Background shared question")
        let sendReady=expectation(for:NSPredicate(format:"enabled == true"),evaluatedWith:app.buttons["chat-send"])
        wait(for:[sendReady],timeout:10);app.buttons["chat-send"].tap()
        XCTAssertTrue(try fixture("/wait-background")["started"] as? Bool == true)
        XCTAssertTrue(app.buttons["停止回答"].waitForExistence(timeout:8))
        backgroundInput.tap();backgroundInput.typeText("Follow-up while computer is answering")
        app.buttons["chat-send"].tap()
        XCTAssertTrue(app.staticTexts["等待上一条回答完成…"].waitForExistence(timeout:5))
        XCTAssertFalse(app.staticTexts["待发送 · 连接后由电脑处理"].exists)
        app.terminate();_ = try fixture("/finish-background")
        app.launch();app.tabBars.buttons["聊天"].tap()
        XCTAssertTrue(app.staticTexts["Background shared answer"].waitForExistence(timeout:20),app.debugDescription)
        XCTAssertTrue(app.staticTexts["Synthetic fixture answer [1]"].waitForExistence(timeout:20))
        XCTAssertEqual(try fixture("/chat-inspect")["background_calls"] as? Int,1)
        let shot=XCTAttachment(screenshot:app.screenshot());shot.name="Shared desktop chat on iPhone";shot.lifetime = .keepAlways;add(shot)
        app.buttons["新建聊天"].tap()
        XCTAssertTrue(app.staticTexts["继续这段对话，电脑会结合相同的上下文处理"].waitForExistence(timeout:10))
        app.buttons["会话"].tap();app.buttons["Shared fixture chat"].tap()
        XCTAssertTrue(app.staticTexts["Background shared answer"].waitForExistence(timeout:10))
    }

    @MainActor func testManualComputerOrderSurvivesRelaunch() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        clearSavedComputers(app)

        let first = try fixture("/pair.json")
        app.open(URL(string: first["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/approve")
        XCTAssertTrue(app.tabBars.buttons["连接"].waitForExistence(timeout:20))
        app.tabBars.buttons["连接"].tap()
        XCTAssertTrue(app.staticTexts["当前电脑 · Fixture Mac"].waitForExistence(timeout:10))
        XCTAssertFalse(app.buttons["computer-order"].exists)

        let second = try fixture("/second/pair.json")
        app.open(URL(string: second["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/second/approve")
        XCTAssertTrue(app.staticTexts["当前电脑 · Home Mac"].waitForExistence(timeout:20))
        let order = app.buttons["computer-order"]
        XCTAssertTrue(order.waitForExistence(timeout:5))
        order.tap()
        let workRow = app.cells.containing(.staticText, identifier: "Fixture Mac").firstMatch
        let homeRow = app.cells.containing(.staticText, identifier: "Home Mac").firstMatch
        XCTAssertTrue(homeRow.waitForExistence(timeout:5))
        XCTAssertLessThan(workRow.frame.midY, homeRow.frame.midY)
        let handle = homeRow.descendants(matching:.any).matching(
            NSPredicate(format:"label CONTAINS[c] 'Reorder'")).firstMatch
        XCTAssertTrue(handle.exists, homeRow.debugDescription)
        handle.coordinate(withNormalizedOffset:CGVector(dx:0.5,dy:0.5)).press(
            forDuration:0.4, thenDragTo:workRow.coordinate(withNormalizedOffset:CGVector(dx:0.9,dy:0.05)))
        order.tap()
        XCTAssertLessThan(homeRow.frame.midY, workRow.frame.midY)
        XCTAssertTrue(app.staticTexts["当前电脑 · Home Mac"].exists)
        app.terminate()
        app.launch()
        app.tabBars.buttons["连接"].tap()
        XCTAssertTrue(homeRow.waitForExistence(timeout:5))
        XCTAssertLessThan(homeRow.frame.midY, workRow.frame.midY)
        XCTAssertTrue(app.staticTexts["当前电脑 · Home Mac"].exists)
    }

    @MainActor func testZZMultipleComputersKeepCachesAndOutboxesSeparate() throws {
        continueAfterFailure=false
        let app=XCUIApplication();app.launch();clearSavedComputers(app)
        let ids=try fixture("/computers"),work=ids["first"] as! String,home=ids["second"] as! String
        if app.tabBars.buttons["连接"].exists {app.tabBars.buttons["连接"].tap()}
        // Start with a fresh approved work computer, then add the home computer.
        let first=try fixture("/pair.json");app.open(URL(string:first["url"] as! String)!)
        if app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20) {_ = try fixture("/approve")}
        XCTAssertTrue(app.tabBars.buttons["连接"].waitForExistence(timeout:20))
        app.tabBars.buttons["连接"].tap()
        app.buttons["computer-rename-"+work].tap()
        app.alerts.textFields.firstMatch.tap();app.alerts.textFields.firstMatch.typeText("公司电脑")
        app.alerts.buttons["保存"].tap()
        XCTAssertTrue(app.staticTexts["当前电脑 · 公司电脑"].waitForExistence(timeout:5))
        app.tabBars.buttons["检索"].tap()
        XCTAssertTrue(app.buttons.containing(NSPredicate(format:"label CONTAINS 'Reference fixture'")).firstMatch.waitForExistence(timeout:10))
        app.tabBars.buttons["聊天"].tap();app.buttons["会话"].tap();app.buttons["Shared fixture chat"].tap()
        XCTAssertTrue(app.navigationBars["Shared fixture chat"].waitForExistence(timeout:10))
        // Start a list refresh on A; its delayed completion must never appear on B.
        app.tabBars.buttons["检索"].tap();_ = try fixture("/hold-items");app.buttons["搜索资料"].tap()
        let second=try fixture("/second/pair.json");app.open(URL(string:second["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["请在 Mac 上核对数字并允许配对"].waitForExistence(timeout:20))
        _ = try fixture("/second/approve");_ = try fixture("/release-items")
        XCTAssertTrue(app.staticTexts["当前电脑 · Home Mac"].waitForExistence(timeout:20),app.debugDescription)
        app.tabBars.buttons["检索"].tap()
        XCTAssertTrue(app.buttons.containing(NSPredicate(format:"label CONTAINS 'Home-only reference'")).firstMatch.waitForExistence(timeout:15))
        XCTAssertFalse(app.buttons.containing(NSPredicate(format:"label CONTAINS 'Reference fixture'")).firstMatch.exists)
        app.tabBars.buttons["聊天"].tap()
        XCTAssertTrue(app.staticTexts["Home private reply"].waitForExistence(timeout:10))
        XCTAssertFalse(app.staticTexts["Desktop context fixture"].exists,"Same chat/message IDs on two Macs must remain isolated")
        app.tabBars.buttons["连接"].tap()
        XCTAssertTrue(app.buttons["computer-select-"+work].exists)
        app.buttons["computer-select-"+work].tap()
        XCTAssertTrue(app.staticTexts["当前电脑 · 公司电脑"].waitForExistence(timeout:10))
        _ = try fixture("/offline")
        app.terminate();app.launch();app.tabBars.buttons["归档"].tap()
        let editor=app.textViews["归档内容"];editor.tap();editor.typeText("Company queued note");app.buttons["完成"].tap()
        app.buttons["暂存，连接后发送"].tap()
        let queued=app.staticTexts.matching(NSPredicate(format:"identifier BEGINSWITH 'capture-outbox-' AND label == 'Company queued note'")).firstMatch
        for _ in 0..<3 where !queued.exists {app.swipeUp()}
        XCTAssertTrue(queued.waitForExistence(timeout:5),app.debugDescription)
        app.tabBars.buttons["聊天"].tap()
        XCTAssertTrue(app.navigationBars["Shared fixture chat"].waitForExistence(timeout:3),"Company chat cache survives switching and restart")
        let input=app.textFields["chat-input"].exists ? app.textFields["chat-input"]:app.textViews["chat-input"]
        input.tap();input.typeText("Company unsent input");app.buttons["完成"].tap()
        app.tabBars.buttons["连接"].tap();app.buttons["computer-select-"+home].tap()
        XCTAssertTrue(app.staticTexts["当前电脑 · Home Mac"].waitForExistence(timeout:10))
        app.tabBars.buttons["归档"].tap();XCTAssertFalse(app.staticTexts["Company queued note"].exists)
        app.tabBars.buttons["聊天"].tap();XCTAssertTrue(app.staticTexts["Home private reply"].waitForExistence(timeout:10))
        let homeInput=app.textFields["chat-input"].exists ? app.textFields["chat-input"]:app.textViews["chat-input"]
        XCTAssertTrue((homeInput.value as? String ?? "").isEmpty || homeInput.value as? String=="发消息，继续这段对话…")
        app.tabBars.buttons["连接"].tap();app.buttons["computer-select-"+work].tap();app.tabBars.buttons["聊天"].tap()
        let restoredInput=app.textFields["chat-input"].exists ? app.textFields["chat-input"]:app.textViews["chat-input"]
        XCTAssertEqual(restoredInput.value as? String,"Company unsent input")
        app.tabBars.buttons["连接"].tap();app.buttons["computer-select-"+home].tap()
        app.terminate();_ = try fixture("/second/offline");app.launch();app.tabBars.buttons["聊天"].tap()
        XCTAssertTrue(app.staticTexts["Home private reply"].waitForExistence(timeout:3),"Home chat cache survives restart while offline")
        app.tabBars.buttons["连接"].tap();app.buttons["computer-select-"+work].tap()
        app.tabBars.buttons["归档"].tap()
        for _ in 0..<3 where !queued.exists {app.swipeUp()}
        XCTAssertTrue(queued.waitForExistence(timeout:3),app.debugDescription)
        app.swipeDown()
        _ = try fixture("/online")
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format:"label BEGINSWITH '已连接'")).firstMatch.waitForExistence(timeout:20))
        let gone=NSPredicate(format:"exists == false");expectation(for:gone,evaluatedWith:queued);waitForExpectations(timeout:15)
        XCTAssertTrue((try fixture("/first/inspect")["titles"] as! [String]).contains("Company queued note"))
        XCTAssertFalse((try fixture("/second/inspect")["titles"] as! [String]).contains("Company queued note"))
        _ = try fixture("/second/online")
        // Cancelling a new approval leaves the active computer and saved list intact.
        app.tabBars.buttons["连接"].tap()
        let repair=try fixture("/second/pair.json");app.open(URL(string:repair["url"] as! String)!)
        XCTAssertTrue(app.staticTexts["当前电脑 · Home Mac"].waitForExistence(timeout:15))
        app.tabBars.buttons["连接"].tap()
        XCTAssertTrue(app.buttons["computer-select-"+work].exists)
        let unapproved=try fixture("/third/pair.json");app.open(URL(string:unapproved["url"] as! String)!)
        XCTAssertTrue(app.buttons["取消添加电脑"].waitForExistence(timeout:20))
        app.buttons["取消添加电脑"].tap()
        XCTAssertTrue(app.staticTexts["当前电脑 · Home Mac"].waitForExistence(timeout:10))
        XCTAssertFalse(app.staticTexts["Unapproved Mac"].exists)
        let canRemove=NSPredicate(format:"enabled == true");expectation(for:canRemove,evaluatedWith:app.buttons["computer-remove-"+home]);waitForExpectations(timeout:10)
        let shot=XCTAttachment(screenshot:app.screenshot());shot.name="Multiple paired computers";shot.lifetime = .keepAlways;add(shot)
        app.buttons["computer-remove-"+home].tap();app.buttons["解除配对"].tap()
        XCTAssertTrue(app.buttons["computer-select-"+work].waitForExistence(timeout:5),"Removing active computer must not remove the other pairing")
        XCTAssertFalse(app.staticTexts["当前电脑 · 公司电脑"].exists,"Removing active computer must not silently send to another Mac")
        app.buttons["computer-select-"+work].tap()
        XCTAssertTrue(app.staticTexts["当前电脑 · 公司电脑"].waitForExistence(timeout:10))
    }
}
