import QtQuick 2.0
import Sailfish.Silica 1.0

Column {
    id: section
    width: parent.width
    property string title
    property string summary
    property bool expanded: false
    default property alias controls: body.data
    signal toggled()

    // Explicit children keep the header outside the collapsible content.
    children: [
        BackgroundItem {
            id: header
            width: section.width
            height: Math.max(Theme.itemSizeMedium, captions.height + 2 * Theme.paddingMedium)
            onClicked: section.toggled()
            Column {
                id: captions
                x: Theme.horizontalPageMargin
                width: parent.width - 2*x - Theme.iconSizeSmall - Theme.paddingMedium
                anchors.verticalCenter: parent.verticalCenter
                Label {
                    width: parent.width
                    color: section.expanded || header.highlighted ? Theme.highlightColor : Theme.primaryColor
                    text: section.title
                    font.bold: section.expanded
                    wrapMode: Text.Wrap
                }
                Label {
                    width: parent.width
                    visible: !section.expanded && text.length > 0
                    text: section.summary
                    color: Theme.secondaryColor
                    font.pixelSize: Theme.fontSizeSmall
                    truncationMode: TruncationMode.Fade
                }
            }
            Label {
                anchors.right: parent.right
                anchors.rightMargin: Theme.horizontalPageMargin
                anchors.verticalCenter: parent.verticalCenter
                color: Theme.highlightColor
                text: section.expanded ? "▾" : "▸"
            }
            Rectangle {
                x: Theme.horizontalPageMargin
                width: parent.width - 2*x
                height: 1
                color: Theme.secondaryColor
                opacity: 0.3
            }
        },
        Column {
            id: body
            width: section.width
            visible: section.expanded
            spacing: Theme.paddingSmall
        }
    ]
}
