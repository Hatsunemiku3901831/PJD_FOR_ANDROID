package dev.pjdfa.game

internal enum class Entry { ICON, SHORTCUT, GAME_MENU, SHARE, RECENTS, RETRY, WITHOUT_MODS }

// 准备属于主进程，转屏不变。新的管理或分享意图只撤销自动启动，做底仍可完成。
internal class LaunchRequest {
    private var number = 0L
    fun begin() = ++number
    fun current(id: Long) = number == id
    fun arrive(entry: Entry) {
        if (entry == Entry.SHARE || entry == Entry.SHORTCUT || entry == Entry.GAME_MENU) number++
    }
}

internal data class LaunchCheck(
    val game: GameStatus,
    val failure: GameFailure? = null,
    val previousReason: String? = null,
    val modError: String? = (game as? Ready)?.modError,
    val preparationError: String? = null,
)

internal sealed interface Destination
internal data object Inspect : Destination
internal data object Resume : Destination
internal data class Setup(val upgrade: Boolean = false) : Destination
internal data object ConfirmImport : Destination
internal data class Manage(
    val reason: String? = null, val withoutModsFirst: Boolean = false, val canBypass: Boolean = true,
) : Destination
internal data class Prepare(val entry: Entry, val buildBase: Boolean, val cleanup: Boolean = false) : Destination
internal data class Start(val game: Ready, val withoutMods: Boolean) : Destination

// 快捷方式和分享不进检查。重试只跳过上次异常，不能跳过缺文件和格式错误。
internal fun route(entry: Entry, running: Boolean, check: LaunchCheck? = null, pendingDownload: Boolean = false): Destination = when {
    entry == Entry.SHARE -> ConfirmImport
    entry == Entry.SHORTCUT || entry == Entry.GAME_MENU -> Manage()
    running -> Resume
    pendingDownload && (entry == Entry.ICON || entry == Entry.RECENTS) -> Manage()
    check == null -> Inspect
    check.game === missingBase -> check.preparationError?.let { Manage(it, canBypass = false) }
        ?: Prepare(entry, buildBase = true)
    check.game is Unavailable -> check.game.missing?.let { Setup(it == Missing.UPGRADE) } ?: Manage(check.game.reason)
    entry != Entry.WITHOUT_MODS && (check.game as Ready).oldBase -> Manage(check.preparationError)
    entry != Entry.WITHOUT_MODS && (check.game as Ready).reapply ->
        check.preparationError?.let { Manage(it) } ?: Prepare(entry, buildBase = false)
    entry != Entry.WITHOUT_MODS && check.modError != null -> Manage(check.modError, true)
    entry in listOf(Entry.ICON, Entry.RECENTS) && check.failure != null ->
        Manage(check.failure.message, check.failure.reason == check.previousReason)
    entry != Entry.WITHOUT_MODS && (check.game as Ready).cleanup ->
        check.preparationError?.let { Manage(it) } ?: Prepare(entry, buildBase = false, cleanup = true)
    else -> Start(check.game as Ready, entry == Entry.WITHOUT_MODS)
}
