package dev.pjdfa.game.work

internal interface WorkCallbacks {
    fun progress(stage: String, done: Long, total: Long, written: Long)
    fun cancelled(): Boolean
}

/** 只由工作进程首次调用时装载。请求和应答是 UTF-8，回调在调用线程同步执行。 */
internal object Kit {
    init {
        System.loadLibrary("pjdfjni")
    }

    external fun call(operation: String, request: ByteArray, hooks: WorkCallbacks): ByteArray
    external fun version(): String
}
