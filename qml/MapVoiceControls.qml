import QtQuick 2.0
import Sailfish.Silica 1.0

Row {
    id: voiceControls
    property var navigation
    readonly property bool cameraPois: !!navigation && navigation.mapPoiVisible("camera")
    function localized(de, en) { return navigation ? navigation.tr(de, en) : de }
    readonly property bool freeDrive: !!navigation && navigation.freeDrive && !navigation.guiding
    readonly property bool cameraMuted: !!navigation && (freeDrive ? !navigation.freeDriveCameraVoice : navigation.cameraMuted)
    visible: !!navigation && (navigation.guiding || (freeDrive && cameraPois))
    spacing: Theme.paddingSmall
    MapControl {
        overMap: true
        width: Theme.itemSizeSmall
        visible: !!voiceControls.navigation && voiceControls.navigation.guiding
        selected: !!voiceControls.navigation && !voiceControls.navigation.maneuverMuted
        iconSource: selected ? "image://theme/icon-m-speaker" : "image://theme/icon-m-speaker-mute"
        Accessible.name: selected ? voiceControls.localized("Navi-Ansagen stummschalten", "Mute navigation prompts")
                                  : voiceControls.localized("Navi-Ansagen einschalten", "Unmute navigation prompts")
        onClicked: voiceControls.navigation.maneuverMuted = !voiceControls.navigation.maneuverMuted
    }
    MapControl {
        overMap: true
        width: Theme.itemSizeSmall
        visible: voiceControls.cameraPois
        selected: !!voiceControls.navigation && !voiceControls.cameraMuted
        iconSource: "image://theme/icon-m-camera"
        badgeSource: selected ? "image://theme/icon-m-speaker" : "image://theme/icon-m-speaker-mute"
        Accessible.name: selected ? voiceControls.localized("Blitzeransagen stummschalten", "Mute speed camera alerts")
                                  : voiceControls.localized("Blitzeransagen einschalten", "Unmute speed camera alerts")
        onClicked: {
            if (voiceControls.freeDrive)
                voiceControls.navigation.saveExtra("freedrive_camera_voice", voiceControls.cameraMuted)
            else
                voiceControls.navigation.cameraMuted = !voiceControls.cameraMuted
        }
    }
}
