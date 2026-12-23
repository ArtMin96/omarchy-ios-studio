import QtQuick
import QtTest
import "../../lib/Calls.js" as Calls

// Where the calls popup is: clamping, snapping, the corner it is measured from, which way it grows, and the saved file.
TestCase {
  name: "CallsPlace"
  readonly property var area: ({ w: 1280, h: 874 })          // without the bar
  readonly property var pill: ({ w: 290, h: 36 })
  readonly property var card: ({ w: 352, h: 329 })
  readonly property int gap: 5

  function test_home_is_the_top_right() {
    compare(JSON.stringify(Calls.boxOf(Calls.HOME, pill, area, gap)), '{"x":985,"y":5}')
    compare(JSON.stringify(Calls.boxOf(Calls.HOME, card, area, gap)), '{"x":923,"y":5}')
  }
  function test_it_stays_on_the_screen() {
    compare(JSON.stringify(Calls.clampBox(-400, 9000, pill, area, gap)), '{"x":5,"y":833}')
    compare(JSON.stringify(Calls.clampBox(9000, -400, pill, area, gap)), '{"x":985,"y":5}')
    compare(JSON.stringify(Calls.clampBox(50, 50, { w: 2000, h: 2000 }, area, gap)), '{"x":5,"y":5}')      // larger than the screen
  }
  function test_it_snaps_to_edges_and_corners() {
    const at = (x, y) => JSON.stringify(Calls.placeAt(x, y, pill, area, gap, 24))
    compare(at(970, 20), JSON.stringify(Calls.HOME))
    compare(at(20, 820), '{"right":false,"bottom":true,"x":0,"y":0}')
    compare(at(20, 200), '{"right":false,"bottom":false,"x":0,"y":195}')
    compare(at(600, 822), '{"right":true,"bottom":true,"x":385,"y":0}')
    compare(at(400, 300), '{"right":false,"bottom":false,"x":395,"y":295}')
    compare(at(-900, -900), '{"right":false,"bottom":false,"x":0,"y":0}')
  }
  function test_a_place_restores_to_where_it_was_dropped() {
    for (const [x, y] of [[5, 5], [100, 700], [640, 400], [985, 833], [700, 60]]) {
      const box = Calls.boxOf(Calls.placeAt(x, y, pill, area, gap, 0), pill, area, gap)
      compare(box.x, x)
      compare(box.y, y)
    }
  }
  function test_it_grows_away_from_its_corner_and_never_off_the_screen() {
    for (const [x, y] of [[5, 5], [5, 833], [985, 833], [985, 5], [500, 700], [500, 420], [900, 440]]) {
      const place = Calls.placeAt(x, y, pill, area, gap, 0), a = Calls.boxOf(place, pill, area, gap), b = Calls.boxOf(place, card, area, gap)
      verify(b.x >= gap && b.y >= gap && b.x + card.w <= area.w - gap && b.y + card.h <= area.h - gap, x + "," + y)
      if (place.right) compare(b.x + card.w, a.x + pill.w)
      else compare(b.x, a.x)
      const fits = (place.bottom ? a.y + pill.h : area.h - a.y) - gap >= card.h
      if (fits && place.bottom) compare(b.y + card.h, a.y + pill.h)
      else if (fits) compare(b.y, a.y)
    }
  }
  function test_a_smaller_screen() {
    const place = { right: true, bottom: true, x: 900, y: 700 }
    compare(JSON.stringify(Calls.boxOf(place, pill, { w: 640, h: 424 }, gap)), '{"x":5,"y":5}')
  }

  function test_the_file() {
    const there = { right: false, bottom: true, x: 12, y: 0 }
    let text = Calls.writePlaces({}, "eDP-1", there)
    compare(JSON.stringify(Calls.readPlaces(text)["eDP-1"]), JSON.stringify(there))
    text = Calls.writePlaces(Calls.readPlaces(text), "DP-3", Calls.HOME)
    compare(Object.keys(Calls.readPlaces(text)).join(), "eDP-1,DP-3")
    text = Calls.writePlaces(Calls.readPlaces(text), "eDP-1", Calls.HOME)
    compare(Calls.readPlaces(text)["eDP-1"].right, true)
  }
  function test_a_damaged_file_counts_as_missing() {
    for (const bad of ["", undefined, "{", "null", "[]", "3", '{"places": 4}', '{"places": {"a": null}}', '{"places": {"a": {"right": 1, "bottom": true, "x": 1, "y": 1}}}',
                       '{"places": {"a": {"right": true, "bottom": true, "x": -1, "y": 1}}}', '{"places": {"a": {"right": true, "bottom": true, "x": 1e9, "y": 1}}}',
                       '{"places": {"a": {"right": true, "bottom": true, "x": "1", "y": 1}}}'])
      compare(Object.keys(Calls.readPlaces(bad)).length, 0, String(bad))
    const half = Calls.readPlaces('{"places": {"bad": {}, "good": {"right": true, "bottom": true, "x": 1.4, "y": 2}}}')
    compare(JSON.stringify(half), '{"good":{"right":true,"bottom":true,"x":1,"y":2}}')
  }
  function test_the_file_stays_small() {
    let places = {}
    for (let i = 0; i < 60; i++) places = Calls.readPlaces(Calls.writePlaces(places, "M" + i, Calls.HOME))
    compare(Object.keys(places).length, Calls.MAX_PLACES)
    verify("M59" in places)
    verify(!("M0" in places))
  }
}
