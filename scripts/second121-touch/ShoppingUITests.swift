import XCTest

// Exercise the actual Safari app with XCTest taps on an ephemeral simulator.
// No JavaScript injection, checkout credentials, forms or feedback submissions.
final class ShoppingUITests: XCTestCase {
    @MainActor
    func testNativeSafari() throws {
        continueAfterFailure = false
        let browser = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        let root = "https://second-121.samq2106.chatgpt.site/"
        func page(_ path: String) {
            let url = URL(string: root + path)!
            if #available(iOS 26.0, *), path.isEmpty {
                // Safari can leave the very first URL on the system Start Page.
                // Activate the browser already opened by simctl, preserving the tab.
                browser.activate()
            } else {
                browser.open(url)
            }
            XCTAssertTrue(browser.wait(for: .runningForeground, timeout: 45))
            // A new simulator can present Safari's introduction.
            if browser.staticTexts["Welcome to Safari"].exists && browser.buttons["Continue"].exists {
                browser.buttons["Continue"].tap()
            }
            if #available(iOS 26.0, *) {
                let ready = browser.webViews.descendants(matching: .any)
                    .matching(NSPredicate(format: "label CONTAINS[c] %@ OR label CONTAINS[c] %@", path.isEmpty ? "approve" : "60 seconds", path.isEmpty ? "Book for" : "Play the 60-second"))
                    .firstMatch
                if !ready.waitForExistence(timeout: 20) {
                    print("Reopening the requested URL after Safari startup")
                    browser.open(url)
                }
                if !ready.waitForExistence(timeout: 65) {
                    let start = browser.collectionViews["StartPageCollectionView"].exists
                    print("Start Page visible: \(start)")
                    print(String(browser.debugDescription.prefix(7000)))
                    XCTFail("Safari did not load the requested Second 121 screen")
                }
            }
        }
        func find(_ name: String) -> XCUIElement {
            let item = browser.webViews.descendants(matching: .any)
                .matching(NSPredicate(format: "label == %@ OR identifier == %@", name, name)).firstMatch
            guard item.waitForExistence(timeout: 45) else {
                print("Missing \(name) in Safari")
                print(String(browser.debugDescription.prefix(5500)))
                XCTFail("Could not locate \(name)")
                return item
            }
            return item
        }
        func tap(_ name: String) {
            let item = find(name)
            item.tap()
            print("XCTest tap \(name)")
        }

        page("")
        let buy = find("Book for €183")
        let check = find("Check booking first")
        print("Native Safari choices \(buy.frame) \(check.frame)")
        XCTAssertFalse(buy.frame.intersects(check.frame))
        XCTAssertGreaterThanOrEqual(buy.frame.height, 44)
        XCTAssertGreaterThanOrEqual(check.frame.height, 44)
        tap("Book for €183")
        let receipt = find("Replay and check first")
        XCTAssertTrue(receipt.exists)
        print("PASS  iPhone checkout reached the duplicate booking")
        tap("Replay and check first")
        XCTAssertTrue(find("When is €363 correct?").exists)
        print("PASS  iPhone replay reached the recovered booking")

        page("#watch")
        tap("Play the 60-second walkthrough")
        tap("Play Retries from 0:47")
        tap("Play €363 from 0:15")
        tap("Try the checkout")
        XCTAssertTrue(find("Check the order").exists)
        print("PASS  iPhone film controls and Vendure link")
    }
}
