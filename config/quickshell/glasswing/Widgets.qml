// Desktop widgets: clock, calendar, weather, now playing. Sits behind windows.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Services.Mpris

PanelWindow {
    id: win
    readonly property size scr: Qt.size(screen ? screen.width : 1920, screen ? screen.height : 1200)
    anchors { top: true; left: true }
    implicitWidth: Theme.colX + Theme.colW + 24
    implicitHeight: Theme.studyY + 8
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Bottom
    WlrLayershell.namespace: "glasswing-widgets"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.OnDemand
    mask: Region { item: column }

    SystemClock { id: clock; precision: SystemClock.Minutes }

    Item {
        id: column
        x: Theme.colX; y: Theme.colY; width: Theme.colW; height: Theme.studyY - Theme.colY - Theme.gap

        // ---- clock: time inside a ring that fills as the day passes
        Glass {
            id: clockTile
            width: Theme.tileH; height: Theme.tileH; radius: 40
            gx: column.x; gy: column.y; screenSize: win.scr
            Canvas {
                id: ring
                anchors.fill: parent; anchors.margins: 13
                property real frac: (clock.hours * 60 + clock.minutes) / 1440
                property color c: Theme.accent
                onFracChanged: requestPaint()
                onCChanged: requestPaint()
                onPaint: {
                    const x = getContext("2d"), m = width / 2, r = m - 4, s = -Math.PI / 2;
                    x.reset(); x.lineWidth = 5; x.lineCap = "round";
                    x.strokeStyle = "rgba(255,255,255,0.16)"; x.beginPath(); x.arc(m, m, r, 0, 2 * Math.PI); x.stroke();
                    x.strokeStyle = c; x.beginPath(); x.arc(m, m, r, s, s + 2 * Math.PI * Math.max(frac, 0.002)); x.stroke();
                }
            }
            Column {
                anchors.centerIn: parent
                Label { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDateTime(clock.date, "HH:mm"); font.family: Theme.display; font.pixelSize: 42; font.weight: Font.Medium }
                Label { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDateTime(clock.date, "dddd"); color: Theme.dim; font.pixelSize: 12 }
            }
        }

        // ---- calendar
        Glass {
            id: cal
            anchors.right: parent.right
            width: parent.width - clockTile.width - Theme.gap; height: Theme.tileH; radius: 28
            gx: column.x + x; gy: column.y; screenSize: win.scr
            readonly property int year: clock.date.getFullYear()
            readonly property int month: clock.date.getMonth()
            readonly property int today: clock.date.getDate()
            readonly property int lead: (new Date(year, month, 1).getDay() + 6) % 7      // Monday first
            readonly property int days: new Date(year, month + 1, 0).getDate()
            Label { x: 18; y: 12; text: Qt.formatDateTime(clock.date, "MMMM"); font.weight: Font.Bold; color: Theme.accent }
            Label { anchors.right: parent.right; anchors.rightMargin: 18; y: 12; text: cal.year; color: Theme.dim }
            Grid {
                x: 14; y: 34; columns: 7
                readonly property real cw: (cal.width - 28) / 7
                Repeater {
                    model: ["M", "T", "W", "T", "F", "S", "S"]
                    Label { required property string modelData; width: parent.cw; height: 17; horizontalAlignment: Text.AlignHCenter; text: modelData; color: Theme.dim; font.pixelSize: 10 }
                }
                Repeater {
                    model: cal.lead + cal.days
                    Item {
                        required property int index
                        readonly property int day: index - cal.lead + 1
                        width: parent.cw; height: 19
                        Rectangle { visible: parent.day === cal.today; anchors.centerIn: parent; width: 19; height: 19; radius: 7; color: Theme.accent }
                        Label { anchors.centerIn: parent; visible: parent.day > 0; text: parent.day; font.pixelSize: 11; font.weight: parent.day === cal.today ? Font.Bold : Font.Normal; color: parent.day === cal.today ? "#101218" : Theme.fg }
                    }
                }
            }
        }

        // ---- weather
        Glass {
            id: wx
            y: Theme.tileH + Theme.gap; width: parent.width; height: Theme.weatherH; radius: 28
            gx: column.x; gy: column.y + y; screenSize: win.scr
            property var place: null
            property var now: null
            property string note: ""
            property bool editing: false

            function glyph(c, day) {
                if (c <= 1) return day ? "\ue30d" : "\ue32b";
                if (c === 2) return day ? "\ue302" : "\ue37e";
                if (c === 3) return "\ue312";
                if (c <= 48) return "\ue313";
                if (c <= 57) return "\ue31b";
                if (c <= 67 || (c >= 80 && c <= 82)) return "\ue318";
                if (c <= 77 || c === 85 || c === 86) return "\ue31a";
                return "\ue31d";
            }
            function words(c) {
                if (c === 0) return "Clear"; if (c === 1) return "Mostly clear"; if (c === 2) return "Partly cloudy"; if (c === 3) return "Cloudy";
                if (c <= 48) return "Fog"; if (c <= 57) return "Drizzle"; if (c <= 67) return "Rain"; if (c <= 77) return "Snow";
                if (c <= 82) return "Showers"; if (c <= 86) return "Snow showers"; return "Thunderstorm";
            }
            function get(url, ok) {
                const r = new XMLHttpRequest();
                r.onreadystatechange = () => {
                    if (r.readyState !== XMLHttpRequest.DONE) return;
                    let j = null; try { j = JSON.parse(r.responseText); } catch (e) {}
                    if (r.status === 200 && j) ok(j); else wx.note = "Weather is unavailable right now";
                };
                r.open("GET", url); r.send();
            }
            function find(city) {
                note = "Looking up " + city + "…";
                get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + encodeURIComponent(city), j => {
                    const p = j.results && j.results[0];
                    if (!p) { note = "No place called " + city; return; }
                    place = { name: p.name, lat: Math.round(p.latitude * 100) / 100, lon: Math.round(p.longitude * 100) / 100, unit: p.country_code === "US" ? "fahrenheit" : "celsius" };
                    placeFile.setText(JSON.stringify(place, null, 2) + "\n");
                    editing = false; now = null; refresh();
                });
            }
            function refresh() {
                if (!place) return;
                get("https://api.open-meteo.com/v1/forecast?latitude=" + place.lat + "&longitude=" + place.lon + "&current=temperature_2m,weather_code,is_day&hourly=temperature_2m,weather_code,is_day&daily=temperature_2m_max,temperature_2m_min&forecast_days=2&timezone=auto&temperature_unit=" + (place.unit || "celsius"), j => {
                    const from = j.hourly.time.findIndex(t => t > j.current.time), hours = [];
                    for (let i = from; hours.length < 5 && i < j.hourly.time.length; i++)
                        hours.push({ t: j.hourly.time[i].slice(11, 13), v: Math.round(j.hourly.temperature_2m[i]), c: j.hourly.weather_code[i], d: j.hourly.is_day[i] });
                    now = { v: Math.round(j.current.temperature_2m), c: j.current.weather_code, d: j.current.is_day, hi: Math.round(j.daily.temperature_2m_max[0]), lo: Math.round(j.daily.temperature_2m_min[0]), hours: hours };
                    note = "";
                });
            }
            FileView {
                id: placeFile
                path: Theme.dataDir + "/weather.json"
                printErrors: false
                onLoaded: { try { const p = JSON.parse(text()); if (typeof p.lat === "number" && typeof p.lon === "number") { wx.place = p; wx.refresh(); } } catch (e) {} }
            }
            Timer { interval: wx.note ? 120000 : 1800000; running: wx.place !== null; repeat: true; onTriggered: wx.refresh() }

            Item {
                anchors.fill: parent; anchors.margins: 18
                visible: wx.now !== null && !wx.editing
                Label { id: city; text: wx.place ? wx.place.name : ""; font.weight: Font.DemiBold; font.pixelSize: 14; width: 200
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: wx.editing = true } }
                Label { anchors.right: parent.right; text: wx.note || (wx.now ? wx.words(wx.now.c) + "   " + wx.now.lo + "° – " + wx.now.hi + "°" : ""); color: Theme.dim; font.pixelSize: 12 }
                Row {
                    y: 32; spacing: 12
                    Text { text: wx.now ? wx.glyph(wx.now.c, wx.now.d) : ""; font.family: Theme.icons; font.pixelSize: 34; color: Theme.accent; anchors.verticalCenter: parent.verticalCenter }
                    Label { text: wx.now ? wx.now.v + "°" : ""; font.family: Theme.display; font.pixelSize: 46; font.weight: Font.Medium }
                }
                Row {
                    anchors.right: parent.right; y: 32; spacing: 5
                    Repeater {
                        model: wx.now ? wx.now.hours : []
                        Column {
                            required property var modelData
                            width: 34; spacing: 5
                            Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: modelData.t; color: Theme.dim; font.pixelSize: 11 }
                            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: wx.glyph(modelData.c, modelData.d); font.family: Theme.icons; font.pixelSize: 17; color: Theme.fg }
                            Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: modelData.v + "°"; font.weight: Font.DemiBold; font.pixelSize: 12 }
                        }
                    }
                }
            }
            Column {
                anchors.centerIn: parent; width: parent.width - 48; spacing: 10
                visible: wx.now === null || wx.editing
                Label { anchors.horizontalCenter: parent.horizontalCenter; text: wx.note || (wx.place && !wx.editing ? "Loading weather…" : "Weather for which city?"); font.weight: Font.DemiBold }
                Field { width: parent.width; visible: !wx.place || wx.editing; placeholder: "Type a city and press Enter"; onSubmitted: t => { if (t.trim()) wx.find(t.trim()); } onCancelled: wx.editing = false }
                Label { anchors.horizontalCenter: parent.horizontalCenter; visible: !wx.place; text: "Sent to open-meteo.com only"; color: Theme.dim; font.pixelSize: 11 }
            }
        }

        // ---- now playing
        Glass {
            y: Theme.tileH + Theme.weatherH + Theme.gap * 2; width: parent.width; height: Theme.mediaH; radius: 28
            gx: column.x; gy: column.y + y; screenSize: win.scr
            MediaRow { anchors.fill: parent; anchors.margins: 14 }
        }
    }
}
