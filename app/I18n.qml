pragma Singleton

import QtQml
import QtCore
import "translations.js" as Translations

QtObject {
    readonly property var languages: Translations.languages
    readonly property string language: Translations.languageFor(preferences.language, Qt.locale().name)
    readonly property var locale: Qt.locale(language)
    readonly property bool rightToLeft: language === "ar"

    readonly property Settings preferences: Settings {
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/raytone-models/ui.ini"
        property string language: ""
    }

    function select(language) {
        if (Translations.supports(language)) preferences.language = language
    }

    function tr(source = "", ...values) {
        return format(Translations.translate(language, source), values)
    }

    function monitorTime(age, paused, axis = false) {
        return Translations.monitorTime(language, age, paused, axis)
    }

    function plural(count, singular, other) {
        return format(Translations.plural(language, count, singular, other), [count])
    }

    function isolate(text) {
        return rightToLeft ? Translations.isolate(text) : text
    }

    function format(template, values) {
        if (rightToLeft)
            values = values.map(value => Number.isInteger(value) ? value.toLocaleString(locale, "f", 0) : value)
        return Translations.interpolate(template, values, rightToLeft)
    }
}
