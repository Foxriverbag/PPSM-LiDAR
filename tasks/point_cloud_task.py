"""使用 Qt 线程池执行可取消的完整点云统计。"""

import logging
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal

from core.airborne.statistics import TaskCancelled, summarize_point_cloud


class TaskSignals(QObject):
    progress = Signal(int)
    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal()


class PointCloudStatisticsTask(QRunnable):
    def __init__(self, path: str) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.path = path
        self.signals = TaskSignals()
        self._cancel = Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            result = summarize_point_cloud(
                self.path, self.signals.progress.emit, self._cancel.is_set
            )
        except TaskCancelled:
            logging.getLogger("ppsm_lidar").info("点云统计任务已取消：%s", self.path)
            self.signals.cancelled.emit()
        except Exception as error:
            logging.getLogger("ppsm_lidar").exception("点云统计任务失败：%s", self.path)
            self.signals.failed.emit(str(error))
        else:
            self.signals.completed.emit(result)
