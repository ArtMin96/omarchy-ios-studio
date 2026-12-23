import QtQuick
import "../../lib/Calls.js" as Calls

// CallPhoto for the software renderer (a computer without a graphics card, or QT_QUICK_BACKEND=software), which has no
// shaders and clips to rectangles only: there nothing can cut a picture round, so a Canvas paints it into a round path.
// A Canvas reads the file itself, and only to fit into a size, so it asks for twice the circle and paints the middle
// of what it got. Qt keeps what a Canvas has read until unloadImage(), so that is called when the photo goes.
Canvas {
  id: root
  property string path: ""
  property bool ready: false
  property bool loading: false
  readonly property string file: Calls.fileUrl(path)
  readonly property size pixels: Qt.size(Math.ceil(width * Px.ratio), Math.ceil(height * Px.ratio))
  property string read: ""                 // the file it has asked Qt for, and has to give back

  function load() {
    if (read !== "") unloadImage(read)
    read = pixels.width > 0 && pixels.height > 0 ? file : ""                   // nothing to read it for before it has a size
    ready = false
    loading = file !== ""
    if (read === "") return requestPaint()
    loadImage(read, Qt.size(2 * pixels.width, 2 * pixels.height))
    settle()                               // nothing is signalled for a file that was read at once
  }
  function settle() {
    if (read === "" || isImageLoading(read)) return
    loading = false
    ready = isImageLoaded(read)
    requestPaint()
  }
  onFileChanged: load()
  onPixelsChanged: load()
  onImageLoaded: settle()
  onPaint: {
    const ctx = getContext("2d")
    ctx.reset()
    if (!ready) return
    const picture = ctx.createImageData(read)                                  // for its shape
    const scale = Math.max(width / picture.width, height / picture.height)
    const w = picture.width * scale, h = picture.height * scale
    ctx.beginPath()
    ctx.arc(width / 2, height / 2, Math.min(width, height) / 2, 0, 2 * Math.PI)
    ctx.clip()
    ctx.drawImage(read, (width - w) / 2, (height - h) / 2, w, h)
  }
  Component.onDestruction: if (read !== "") unloadImage(read)
}
