/**
 * Docks MARK-18 into the frame: the page "Prüfen und Aufbewahren" under Server, in place of the area's "Kommt bald".
 */
import { addSettingsCard } from '../extensions'
import { CheckKeepPage } from './CheckKeepPage'

addSettingsCard('check-keep', { key: 'check-keep', render: () => <CheckKeepPage /> })
