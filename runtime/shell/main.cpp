#include <QDirIterator>
#include <QFileSystemWatcher>
#include <QGuiApplication>
#include <QProcess>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQmlError>
#include <QStringList>
#include <QTimer>
#include <QUrl>

class ShellBridge : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString lastError READ lastError NOTIFY lastErrorChanged)
public:
    explicit ShellBridge(QQmlApplicationEngine *engine, const QString &modDir, QObject *parent = nullptr)
        : QObject(parent), m_engine(engine), m_modDir(modDir) {
        m_debounce.setSingleShot(true);
        m_debounce.setInterval(60);

        connect(m_engine, &QQmlEngine::warnings, this, [this](const QList<QQmlError> &warnings) {
            QStringList lines;
            for (const auto &w : warnings)
                lines << w.toString();
            m_lastError = lines.join("\n");
            emit lastErrorChanged();
        });

        connect(&m_debounce, &QTimer::timeout, this, [this]() {
            m_lastError.clear();
            emit lastErrorChanged();
            rescanWatches();
            m_engine->clearComponentCache();
            emit modulesChanged();
        });
        connect(&m_watcher, &QFileSystemWatcher::fileChanged, this, [this]() { m_debounce.start(); });
        connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, [this]() { m_debounce.start(); });
        rescanWatches();
    }

    QString lastError() const { return m_lastError; }

    Q_INVOKABLE QString run(const QString &cmd, int timeoutMs = 3000) {
        QProcess proc;
        proc.start("/bin/sh", {"-c", cmd});
        proc.waitForFinished(timeoutMs);
        return QString::fromUtf8(proc.readAllStandardOutput()).trimmed();
    }

    Q_INVOKABLE void runDetached(const QString &cmd) {
        QProcess::startDetached("/bin/sh", {"-c", cmd});
    }

signals:
    void modulesChanged();
    void lastErrorChanged();

private:
    void rescanWatches() {
        if (!m_watcher.files().isEmpty())
            m_watcher.removePaths(m_watcher.files());
        if (!m_watcher.directories().isEmpty())
            m_watcher.removePaths(m_watcher.directories());

        m_watcher.addPath(m_modDir);
        QDirIterator it(m_modDir, QDir::Dirs | QDir::Files | QDir::NoDotAndDotDot, QDirIterator::Subdirectories);
        while (it.hasNext())
            m_watcher.addPath(it.next());
    }

    QQmlApplicationEngine *m_engine;
    QString m_modDir;
    QString m_lastError;
    QFileSystemWatcher m_watcher;
    QTimer m_debounce;
};

int main(int argc, char *argv[]) {
    QGuiApplication app(argc, argv);
    QQmlApplicationEngine engine;

    QString shellQml = (argc > 1) ? QString::fromLocal8Bit(argv[1]) : "/etc/kiosked/Shell.qml";
    QString modDir = qEnvironmentVariable("KIOSKED_MODULES", "/etc/kiosked/modules");
    int rotation = qEnvironmentVariableIntValue("KIOSKED_ROTATE");

    ShellBridge bridge(&engine, modDir);
    engine.rootContext()->setContextProperty("Sh", &bridge);
    engine.rootContext()->setContextProperty("ModulesDir", QUrl::fromLocalFile(modDir).toString());
    engine.rootContext()->setContextProperty("ScreenRotation", rotation);

    engine.load(QUrl::fromLocalFile(shellQml));
    if (engine.rootObjects().isEmpty())
        return 1;

    return app.exec();
}

#include "main.moc"
