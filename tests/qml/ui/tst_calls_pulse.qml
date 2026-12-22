import QtQuick
import QtTest
import "../components/calls"

// The popup's answer to the listener's ping: only after the state before it was taken over.
TestCase {
  id: tc
  name: "CallPulse"

  Component {
    id: serviceComp
    QtObject {
      property bool connected: true
      property var phones: [{ id: "ag0", name: "P", audio: true }]
      property var calls: []
      property bool muted: false
      signal pinged(int seq)
      property var log: []                                   // [seq, the call the popup showed by then]
      function alive(seq) { log = log.concat([[seq, tc.popup && tc.popup.main ? tc.popup.main.id + " " + tc.popup.main.state : ""]]) }
    }
  }
  Component { id: stateComp; CallState {} }
  Component { id: pulseComp; CallPulse {} }
  property var service: null
  property var popup: null
  property var pulse: null

  function call(state) { return { id: "a", phone: "ag0", state: state, number: "", name: "", photo: "", multiparty: false, since: null } }
  function init() {
    service = createTemporaryObject(serviceComp, tc, { calls: [call("incoming")] })
    popup = createTemporaryObject(stateComp, tc, { service: service })
    pulse = createTemporaryObject(pulseComp, tc, { service: service, popup: popup })
    wait(0)
  }

  function test_the_answer_comes_after_the_state() {
    service.calls = [call("active")]
    service.pinged(7)
    compare(service.log.length, 0)                           // not from the socket's signal
    wait(0)
    compare(service.log, [[7, "a active"]])
  }
  function test_a_state_between_the_question_and_the_answer() {
    service.pinged(7)                                        // its answer is queued before the update
    service.calls = [call("active")]
    tryVerify(() => service.log.length > 0)
    compare(service.log, [[7, "a active"]])
  }
  function test_many_questions_one_answer() {
    for (let i = 1; i <= 50; i++) service.pinged(i)
    wait(0)
    compare(service.log.map(l => l[0]), [50])
    wait(20)
    compare(service.log.length, 1)
  }
  function test_no_popup_yet() {
    pulse.popup = null
    service.pinged(3)
    wait(20)
    compare(service.log.length, 0)
    pulse.popup = popup
    tryVerify(() => service.log.length === 1)
    compare(service.log[0][0], 3)
  }
  function test_nobody_asked() {
    pulse.popup = null
    pulse.popup = popup
    service.calls = [call("active")]
    wait(20)
    compare(service.log.length, 0)
  }
}
