import QtQuick
import QtTest
import "../.." as Plugin

// v2.0 2-step onboarding (zero external packages: NetworkManager + CyberGhost account).
TestCase {
  id: testCase
  name: "FirstRunOnboarding"
  visible: true
  when: windowShown
  width: 380
  height: 760

  QtObject {
    id: vpn
    property string setupCardState: "first-run"
    property bool readyNm: false
    property bool readyNetwork: false
    property bool readyRequests: true
    property bool readyCreds: false
    property bool regBusy: false
    property bool busy: false
    property bool connected: false
    property string setupMsg: ""
    property int recheckCalls: 0
    property int linkCalls: 0
    property int disconnectCalls: 0
    property string linkedUsername: ""
    property string linkedPassword: ""

    function recheck() { recheckCalls++ }
    function registerAccount(username, password) {
      linkCalls++
      linkedUsername = username
      linkedPassword = password
    }
    function disconnect() { disconnectCalls++ }
  }

  Component {
    id: factory
    Plugin.SetupCard {
      width: 340
      service: vpn
    }
  }

  function init() {
    vpn.setupCardState = "first-run"
    vpn.readyNm = false
    vpn.readyNetwork = false
    vpn.readyRequests = true
    vpn.readyCreds = false
    vpn.regBusy = false
    vpn.busy = false
    vpn.connected = false
    vpn.setupMsg = ""
    vpn.recheckCalls = 0
    vpn.linkCalls = 0
    vpn.disconnectCalls = 0
    vpn.linkedUsername = ""
    vpn.linkedPassword = ""
  }

  function test_twoStepOnboardingWithoutExternalPackages() {
    var card = createTemporaryObject(factory, this)
    verify(card.visible)
    compare(findChild(card, "setupStepProgress").text, "Step 1 of 2")
    verify(findChild(card, "networkStep").visible)
    compare(findChild(card, "installDependencies"), null)
    verify(!findChild(card, "accountStep").visible)

    vpn.readyNm = true
    vpn.readyNetwork = true
    compare(findChild(card, "setupStepProgress").text, "Step 2 of 2")
    verify(findChild(card, "setupCompletedSummary").visible)
    verify(findChild(card, "setupCompletedSummary").text.indexOf("NetworkManager") >= 0)
    verify(findChild(card, "accountStep").visible)
  }

  function test_missingNetworkExplainsCauseAndAllowsRecheck() {
    var card = createTemporaryObject(factory, this)
    var detail = findChild(card, "networkRequirement")
    verify(detail.visible)
    verify(detail.text.indexOf("not running") >= 0)
    vpn.readyNm = true
    vpn.readyNetwork = false
    verify(detail.text.indexOf("permitted") >= 0)
    findChild(card, "recheckSetup").clicked()
    compare(vpn.recheckCalls, 1)
  }

  function test_accountSubmissionAndPasswordClearing() {
    vpn.readyNm = true
    vpn.readyNetwork = true
    var card = createTemporaryObject(factory, this)
    var userField = findChild(card, "accountUsername")
    var passField = findChild(card, "accountPassword")
    var submitBtn = findChild(card, "linkAccount")
    verify(userField.visible && passField.visible)
    verify(!submitBtn.enabled)

    userField.text = "user@example.com"
    passField.text = "secret-pass"
    verify(submitBtn.enabled)
    passField.accepted()

    compare(vpn.linkCalls, 1)
    compare(vpn.linkedUsername, "user@example.com")
    compare(vpn.linkedPassword, "secret-pass")
    compare(passField.text, "")
  }

  function test_blockedAccountRetainsGuidanceAndDoesNotSubmit() {
    vpn.readyNm = true
    vpn.readyNetwork = true
    vpn.connected = true
    var card = createTemporaryObject(factory, this)
    var userField = findChild(card, "accountUsername")
    var passField = findChild(card, "accountPassword")
    var submitBtn = findChild(card, "linkAccount")
    userField.text = "user@example.com"
    passField.text = "secret-pass"
    verify(!submitBtn.enabled)
    verify(findChild(card, "linkBlockedReason").visible)
    passField.accepted()
    compare(vpn.linkCalls, 0)
    compare(passField.text, "")
  }
}
