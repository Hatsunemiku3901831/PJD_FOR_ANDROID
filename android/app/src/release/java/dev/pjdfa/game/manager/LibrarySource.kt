package dev.pjdfa.game.manager

// 接通工作服务前只保留真实的启动、存档和演奏能力。
internal val appLibrary by lazy { LibrarySession(null) }
