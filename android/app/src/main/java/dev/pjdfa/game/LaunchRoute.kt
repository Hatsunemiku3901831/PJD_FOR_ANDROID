package dev.pjdfa.game

internal enum class Entry { ICON, SHORTCUT, GAME_MENU, SHARE, RECENTS, RETRY, WITHOUT_MODS }

internal data class LaunchCheck(
    val game: GameStatus,
    val failure: GameFailure? = null,
    val previousReason: String? = null,
    val modError: String? = null,
)

internal sealed interface Destination
internal data object Inspect : Destination
internal data object Resume : Destination
internal data object ConfirmImport : Destination
internal data class Manage(val reason: String? = null, val withoutModsFirst: Boolean = false) : Destination
internal data class Start(val game: Ready, val withoutMods: Boolean) : Destination

// 快捷方式和分享不进检查。重试只跳过上次异常，不能跳过缺文件和格式错误。
internal fun route(entry: Entry, running: Boolean, check: LaunchCheck? = null): Destination = when {
    entry == Entry.SHARE -> ConfirmImport
    entry == Entry.SHORTCUT || entry == Entry.GAME_MENU -> Manage()
    running -> Resume
    check == null -> Inspect
    check.game is Unavailable -> Manage(check.game.reason)
    entry != Entry.WITHOUT_MODS && check.modError != null -> Manage(check.modError, true)
    entry in listOf(Entry.ICON, Entry.RECENTS) && check.failure != null ->
        Manage(check.failure.message, check.failure.reason == check.previousReason)
    else -> Start(check.game as Ready, entry == Entry.WITHOUT_MODS)
}
