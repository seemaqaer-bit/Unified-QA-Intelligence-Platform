
from abc import ABC, abstractmethod
from typing import Any

from common_report_schema import NormalizedTestRun


class BaseAdapter(ABC):
    """
    Base interface for all testing framework adapters.
    """

    framework_name: str = ""
    supported_formats: list[str] = []

    @abstractmethod
    def validate(self, report: Any, report_format: str) -> None:
        """
        Validate the incoming report format and structure.
        Raise ValueError when the report is invalid.
        """
        pass

    @abstractmethod
    def parse(self, report: Any, report_format: str) -> Any:
        """
        Parse the framework-specific report.
        """
        pass

    @abstractmethod
    def normalize(
        self,
        parsed_data: Any,
        metadata: dict[str, str]
    ) -> NormalizedTestRun:
        """
        Convert parsed report data into the common report schema.
        """
        pass

