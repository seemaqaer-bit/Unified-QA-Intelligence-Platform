
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors  # type: ignore[reportMissingModuleSource]
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT  # type: ignore[reportMissingModuleSource]
from reportlab.lib.pagesizes import A4  # type: ignore[reportMissingModuleSource]
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle  # type: ignore[reportMissingModuleSource]
from reportlab.lib.units import mm  # type: ignore[reportMissingModuleSource]

from reportlab.platypus import (  # type: ignore[reportMissingModuleSource]
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
    PageBreak,
    KeepTogether
)


# ==================================================
# REPORT THEME
# ==================================================

INDIGO = colors.HexColor("#4F46E5")
DARK = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#6B7280")
LIGHT = colors.HexColor("#F3F4F6")

GREEN = colors.HexColor("#15803D")
AMBER = colors.HexColor("#D97706")
RED = colors.HexColor("#DC2626")

WHITE = colors.white
BORDER = colors.HexColor("#E5E7EB")


# ==================================================
# COMMON HELPERS
# ==================================================

def safe_text(value):

    if value is None or value == "":
        return "N/A"

    return escape(str(value))


def display_percent(value):

    if value is None:
        return "Not available"

    return f"{value}%"


# ==================================================
# PDF GENERATOR
# ==================================================

def build_qa_health_pdf(report: dict) -> bytes:

    """
    Generate a professional consolidated QA Health Report.

    Includes:
        1. Professional cover page
        2. Executive summary
        3. Requirement coverage
        4. Acceptance-criteria details
        5. Test-case review progress
        6. Execution analytics
        7. Failure hotspots
        8. Quality health indicators
        9. Calculation methodology

    Returns PDF bytes without permanently storing the PDF.
    """

    if not isinstance(report, dict):
        raise ValueError("Report data must be a dictionary.")

    output = BytesIO()

    # -----------------------------------------------
    # DOCUMENT CONFIGURATION
    # -----------------------------------------------

    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=22 * mm,
        bottomMargin=18 * mm,
        title="Consolidated QA Health Report",
        author="AI Autonomous Testing Studio",
        subject="Project Quality Analytics"
    )

    styles = getSampleStyleSheet()

    # -----------------------------------------------
    # EXISTING REPORT STYLES
    # -----------------------------------------------

    styles.add(ParagraphStyle(
        name="ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=21,
        leading=26,
        textColor=INDIGO,
        alignment=TA_LEFT,
        spaceAfter=5
    ))

    styles.add(ParagraphStyle(
        name="ReportSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=MUTED,
        spaceAfter=10
    ))

    styles.add(ParagraphStyle(
        name="SectionHeadingCustom",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=16,
        textColor=DARK,
        spaceBefore=13,
        spaceAfter=7,
        keepWithNext=True
    ))

    styles.add(ParagraphStyle(
        name="BodyCustom",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=DARK
    ))

    styles.add(ParagraphStyle(
        name="SmallCustom",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=7,
        leading=9,
        textColor=MUTED
    ))

    styles.add(ParagraphStyle(
        name="TableHeaderCustom",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=9,
        textColor=WHITE
    ))

    styles.add(ParagraphStyle(
        name="TableCellCustom",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.2,
        leading=9,
        textColor=DARK,
        splitLongWords=True
    ))

    styles.add(ParagraphStyle(
        name="TableCellBoldCustom",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=9,
        textColor=DARK,
        splitLongWords=True
    ))

    # -----------------------------------------------
    # COVER PAGE STYLES
    # -----------------------------------------------

    styles.add(ParagraphStyle(
        name="CoverBrand",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        textColor=INDIGO,
        spaceAfter=20
    ))

    styles.add(ParagraphStyle(
        name="CoverTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=27,
        leading=34,
        textColor=DARK,
        alignment=TA_LEFT,
        spaceAfter=12
    ))

    styles.add(ParagraphStyle(
        name="CoverSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=15,
        textColor=MUTED,
        spaceAfter=18
    ))

    styles.add(ParagraphStyle(
        name="CoverMetricLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        textColor=MUTED
    ))

    styles.add(ParagraphStyle(
        name="CoverMetricValue",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=23,
        leading=28,
        textColor=INDIGO,
        spaceBefore=5
    ))

    styles.add(ParagraphStyle(
        name="CoverMetricDetail",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=11,
        textColor=MUTED
    ))

    styles.add(ParagraphStyle(
        name="CoverMeta",
        parent=styles["Normal"],
        fontSize=8,
        leading=12,
        textColor=DARK,
        splitLongWords=True
    ))

    # -----------------------------------------------
    # DATA
    # -----------------------------------------------

    requirement = report.get("requirement_coverage") or {}
    review = report.get("test_case_review") or {}
    execution = report.get("execution_analytics") or {}

    indicators = report.get("health_indicators") or []
    hotspots = report.get("failure_hotspots") or []
    requirements = report.get("requirements") or []

    project_name = report.get(
        "project_name",
        "Unnamed Project"
    )

    overall_status = report.get(
        "overall_status",
        "in_progress"
    )

    report_days = report.get(
        "report_period_days",
        "N/A"
    )

    story = []

    # -----------------------------------------------
    # TABLE HELPERS
    # -----------------------------------------------

    def P(value, style="TableCellCustom"):
        return Paragraph(
            safe_text(value),
            styles[style]
        )

    def make_table(data, widths, header=True):

        table = Table(
            data,
            colWidths=widths,
            repeatRows=1 if header else 0,
            hAlign="LEFT"
        )

        commands = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("GRID", (0, 0), (-1, -1), 0.35, BORDER)
        ]

        if header:

            commands.extend([
                ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
                ("TEXTCOLOR", (0, 0), (-1, 0), WHITE)
            ])

            if len(data) > 1:

                commands.append((
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [WHITE, LIGHT]
                ))

        table.setStyle(TableStyle(commands))

        return table

    # ==================================================
    # PAGE 1 — PROFESSIONAL COVER PAGE
    # ==================================================

    story.append(Spacer(1, 18 * mm))

    story.append(Paragraph(
        "AI AUTONOMOUS TESTING STUDIO",
        styles["CoverBrand"]
    ))

    story.append(Paragraph(
        "PROJECT<br/>QUALITY REPORT",
        styles["CoverTitle"]
    ))

    story.append(Paragraph(
        "Consolidated QA Health Report",
        styles["CoverSubtitle"]
    ))

    story.append(HRFlowable(
        width="100%",
        thickness=2,
        color=INDIGO,
        spaceBefore=5,
        spaceAfter=22
    ))

    story.append(Paragraph(
        safe_text(project_name),
        ParagraphStyle(
            "CoverProjectName",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=24,
            textColor=DARK,
            spaceAfter=8
        )
    ))

    story.append(Paragraph(
        f"Project ID: {safe_text(report.get('project_id'))}",
        styles["CoverMeta"]
    ))

    story.append(Spacer(1, 12 * mm))

    # -----------------------------------------------
    # OVERALL HEALTH STATUS BANNER
    # -----------------------------------------------

    status_labels = {
        "healthy": "HEALTHY",
        "needs_attention": "NEEDS ATTENTION",
        "in_progress": "IN PROGRESS"
    }

    status_label = status_labels.get(
        overall_status,
        overall_status.replace("_", " ").upper()
    )

    status_colors = {
        "healthy": GREEN,
        "needs_attention": RED,
        "in_progress": AMBER
    }

    status_color = status_colors.get(
        overall_status,
        INDIGO
    )

    status_banner = Table(
        [[
            Paragraph(
                "<b>OVERALL PROJECT STATUS</b>",
                styles["CoverMeta"]
            ),
            Paragraph(
                f"<b>{safe_text(status_label)}</b>",
                ParagraphStyle(
                    "CoverStatus",
                    parent=styles["Normal"],
                    fontName="Helvetica-Bold",
                    fontSize=13,
                    alignment=TA_RIGHT,
                    textColor=status_color
                )
            )
        ]],
        colWidths=[88.5 * mm, 88.5 * mm]
    )

    status_banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1),
         colors.HexColor("#F3F4F6")),
        ("BOX", (0, 0), (-1, -1), 0.7, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 13),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 13),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE")
    ]))

    story.append(status_banner)

    story.append(Spacer(1, 13 * mm))

    # -----------------------------------------------
    # COVER KPI CARD HELPER
    # -----------------------------------------------

    def make_metric_card(label, value, detail):

        card = Table(
            [
                [
                    Paragraph(
                        safe_text(label).upper(),
                        styles["CoverMetricLabel"]
                    )
                ],
                [
                    Paragraph(
                        safe_text(value),
                        styles["CoverMetricValue"]
                    )
                ],
                [
                    Paragraph(
                        safe_text(detail),
                        styles["CoverMetricDetail"]
                    )
                ]
            ],
            colWidths=[84 * mm]
        )

        card.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), WHITE),
            ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
            ("LINEBEFORE", (0, 0), (0, -1), 3, INDIGO),
            ("LEFTPADDING", (0, 0), (-1, -1), 11),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8)
        ]))

        return card

    # -----------------------------------------------
    # COVER KPI VALUES
    # -----------------------------------------------

    coverage_value = display_percent(
        requirement.get("approved_coverage_percent")
    )

    review_value = display_percent(
        review.get("approval_rate")
    )

    execution_value = str(
        execution.get("total_executions", 0)
    )

    success_value = display_percent(
        execution.get("success_rate")
    )

    metric_grid = Table(
        [
            [
                make_metric_card(
                    "Approved Requirement Coverage",
                    coverage_value,
                    f"{requirement.get('approved_covered_criteria', 0)} "
                    f"of {requirement.get('total_criteria', 0)} criteria"
                ),

                make_metric_card(
                    "Test Case Approval",
                    review_value,
                    f"{review.get('approved_test_cases', 0)} "
                    f"of {review.get('total_test_cases', 0)} test cases approved"
                )
            ],
            [
                make_metric_card(
                    "Total Executions",
                    execution_value,
                    "Recorded execution runs"
                ),

                make_metric_card(
                    "Execution Success Rate",
                    success_value,
                    f"{execution.get('total_test_results', 0)} "
                    "recorded test results"
                )
            ]
        ],
        colWidths=[88.5 * mm, 88.5 * mm],
        hAlign="LEFT"
    )

    metric_grid.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5)
    ]))

    story.append(metric_grid)

    story.append(Spacer(1, 15 * mm))

    # -----------------------------------------------
    # COVER PROJECT METADATA
    # -----------------------------------------------

    metadata = [
        [
            Paragraph("<b>ENVIRONMENT</b>", styles["CoverMeta"]),
            Paragraph("<b>REPORTING PERIOD</b>", styles["CoverMeta"])
        ],
        [
            Paragraph(
                safe_text(report.get("environment")),
                styles["CoverMeta"]
            ),
            Paragraph(
                f"Last {safe_text(report_days)} days",
                styles["CoverMeta"]
            )
        ],
        [
            Paragraph("<b>APPLICATION URL</b>", styles["CoverMeta"]),
            Paragraph("<b>GENERATED AT</b>", styles["CoverMeta"])
        ],
        [
            Paragraph(
                safe_text(report.get("application_url")),
                styles["CoverMeta"]
            ),
            Paragraph(
                safe_text(report.get("generated_at")),
                styles["CoverMeta"]
            )
        ]
    ]

    metadata_table = Table(
        metadata,
        colWidths=[88.5 * mm, 88.5 * mm]
    )

    metadata_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "TOP")
    ]))

    story.append(KeepTogether([metadata_table]))

    # Start detailed content on a fresh page.
    story.append(PageBreak())

    # ==================================================
    # PAGE 2 ONWARDS — DETAILED REPORT
    # ==================================================

    # -----------------------------------------------
    # REPORT HEADER
    # -----------------------------------------------

    story.append(Paragraph(
        "AI AUTONOMOUS TESTING STUDIO",
        ParagraphStyle(
            "Brand",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            textColor=INDIGO,
            spaceAfter=5
        )
    ))

    story.append(Paragraph(
        "Consolidated QA Health Report",
        styles["ReportTitle"]
    ))

    story.append(Paragraph(
        "Project quality, requirement coverage and test execution analysis",
        styles["ReportSubtitle"]
    ))

    story.append(HRFlowable(
        width="100%",
        thickness=1.2,
        color=INDIGO,
        spaceAfter=12
    ))

    project_data = [
        [
            P("Project", "TableHeaderCustom"),
            P("Environment", "TableHeaderCustom"),
            P("Overall Status", "TableHeaderCustom"),
            P("Reporting Period", "TableHeaderCustom")
        ],
        [
            P(project_name, "TableCellBoldCustom"),
            P(report.get("environment")),
            P(
                overall_status.replace("_", " ").upper(),
                "TableCellBoldCustom"
            ),
            P(f"Last {report_days} days")
        ],
        [
            P("Application URL", "TableHeaderCustom"),
            P("Generated At", "TableHeaderCustom"),
            P("Project ID", "TableHeaderCustom"),
            P("Report Type", "TableHeaderCustom")
        ],
        [
            P(report.get("application_url")),
            P(report.get("generated_at")),
            P(report.get("project_id")),
            P("QA Health Summary")
        ]
    ]

    story.append(make_table(
        project_data,
        [47 * mm, 43 * mm, 43 * mm, 44 * mm]
    ))

    # -----------------------------------------------
    # 1. EXECUTIVE SUMMARY
    # -----------------------------------------------

    story.append(Paragraph(
        "1. Executive Summary",
        styles["SectionHeadingCustom"]
    ))

    story.append(Paragraph(
        "This report consolidates requirement coverage, test-case review "
        "progress and recorded execution results. Metrics reflect the "
        "reporting period and definitions documented in this report.",
        styles["BodyCustom"]
    ))

    # -----------------------------------------------
    # EXECUTIVE METRICS
    # -----------------------------------------------

    executive_data = [
        [
            P("Approved Coverage", "TableHeaderCustom"),
            P("Test Case Approval", "TableHeaderCustom"),
            P("Total Executions", "TableHeaderCustom"),
            P("Execution Success", "TableHeaderCustom")
        ],
        [
            P(
                display_percent(
                    requirement.get("approved_coverage_percent")
                ),
                "TableCellBoldCustom"
            ),

            P(
                display_percent(review.get("approval_rate")),
                "TableCellBoldCustom"
            ),

            P(
                execution.get("total_executions", 0),
                "TableCellBoldCustom"
            ),

            P(
                display_percent(execution.get("success_rate")),
                "TableCellBoldCustom"
            )
        ]
    ]

    story.append(make_table(
        executive_data,
        [44 * mm, 44 * mm, 44 * mm, 45 * mm]
    ))

    # -----------------------------------------------
    # 2. REQUIREMENT COVERAGE
    # -----------------------------------------------

    story.append(Paragraph(
        "2. Requirement and Acceptance-Criteria Coverage",
        styles["SectionHeadingCustom"]
    ))

    coverage_data = [
        [
            P("Metric", "TableHeaderCustom"),
            P("Count", "TableHeaderCustom")
        ],
        [P("Total requirements"), P(requirement.get("total_requirements", 0))],
        [P("Approved requirements"), P(requirement.get("approved_requirements", 0))],
        [P("Pending requirements"), P(requirement.get("pending_requirements", 0))],
        [P("Rejected requirements"), P(requirement.get("rejected_requirements", 0))],
        [P("Total acceptance criteria"), P(requirement.get("total_criteria", 0))],
        [P("Criteria with linked test cases"), P(requirement.get("linked_criteria", 0))],
        [P("Criteria with approved test coverage"), P(requirement.get("approved_covered_criteria", 0))],
        [P("Criteria awaiting approval"), P(requirement.get("criteria_needing_approval", 0))],
        [P("Unlinked criteria"), P(requirement.get("unlinked_criteria", 0))],
        [P("Uncovered criteria"), P(requirement.get("uncovered_criteria", 0))],
        [P("Linked coverage"), P(display_percent(requirement.get("linked_coverage_percent")))],
        [P("Approved coverage"), P(display_percent(requirement.get("approved_coverage_percent")))]
    ]

    story.append(make_table(
        coverage_data,
        [125 * mm, 52 * mm]
    ))

    # -----------------------------------------------
    # ACCEPTANCE-CRITERIA DETAIL
    # -----------------------------------------------

    if requirements:

        story.append(Paragraph(
            "Acceptance-Criteria Detail",
            styles["Heading3"]
        ))

        for req in requirements:

            story.append(Paragraph(
                f"{safe_text(req.get('requirement_key'))} - "
                f"{safe_text(req.get('title'))}",
                styles["BodyCustom"]
            ))

            criterion_data = [[
                P("Criterion", "TableHeaderCustom"),
                P("Description", "TableHeaderCustom"),
                P("Linked", "TableHeaderCustom"),
                P("Approved", "TableHeaderCustom"),
                P("Status", "TableHeaderCustom")
            ]]

            for criterion in req.get("criteria", []):

                criterion_data.append([
                    P(criterion.get("criterion_key")),
                    P(criterion.get("description")),
                    P(criterion.get("linked_test_cases")),
                    P(criterion.get("approved_test_cases")),
                    P(criterion.get("coverage_status"))
                ])

            story.append(make_table(
                criterion_data,
                [35 * mm, 79 * mm, 18 * mm, 20 * mm, 25 * mm]
            ))

            story.append(Spacer(1, 5))

    # -----------------------------------------------
    # 3. TEST-CASE REVIEW
    # -----------------------------------------------

    story.append(Paragraph(
        "3. Test-Case Review Progress",
        styles["SectionHeadingCustom"]
    ))

    review_data = [
        [
            P("Review Metric", "TableHeaderCustom"),
            P("Count / Rate", "TableHeaderCustom")
        ],
        [P("Total test cases"), P(review.get("total_test_cases", 0))],
        [P("Approved"), P(review.get("approved_test_cases", 0))],
        [P("Pending"), P(review.get("pending_test_cases", 0))],
        [P("Rejected"), P(review.get("rejected_test_cases", 0))],
        [P("Other statuses"), P(review.get("other_test_cases", 0))],
        [P("Approval rate"), P(display_percent(review.get("approval_rate")))]
    ]

    story.append(make_table(
        review_data,
        [125 * mm, 52 * mm]
    ))

    # -----------------------------------------------
    # 4. EXECUTION ANALYTICS
    # -----------------------------------------------

    story.append(Paragraph(
        "4. Test Execution Analytics",
        styles["SectionHeadingCustom"]
    ))

    execution_data = [
        [
            P("Execution Metric", "TableHeaderCustom"),
            P("Result", "TableHeaderCustom")
        ],
        [P("Total executions"), P(execution.get("total_executions", 0))],
        [P("Total test results"), P(execution.get("total_test_results", 0))],
        [P("Passed"), P(execution.get("passed_count", 0))],
        [P("Failed"), P(execution.get("failed_count", 0))],
        [P("Timed out"), P(execution.get("timed_out_count", 0))],
        [P("Errors"), P(execution.get("error_count", 0))],
        [P("Skipped"), P(execution.get("skipped_count", 0))],
        [P("Total failures"), P(execution.get("failure_count", 0))],
        [P("Success rate"), P(display_percent(execution.get("success_rate")))],
        [P("Failure rate"), P(display_percent(execution.get("failure_rate")))],
        [
            P("Average duration"),
            P(
                f"{execution.get('average_duration_ms')} ms"
                if execution.get("average_duration_ms") is not None
                else "Not available"
            )
        ]
    ]

    story.append(make_table(
        execution_data,
        [125 * mm, 52 * mm]
    ))

    # -----------------------------------------------
    # 5. FAILURE HOTSPOTS
    # -----------------------------------------------

    story.append(Paragraph(
        "5. Failure Hotspots",
        styles["SectionHeadingCustom"]
    ))

    if hotspots:

        hotspot_data = [[
            P("Test Case ID", "TableHeaderCustom"),
            P("Test Case", "TableHeaderCustom"),
            P("Total", "TableHeaderCustom"),
            P("Failed", "TableHeaderCustom"),
            P("Timed Out", "TableHeaderCustom"),
            P("Errors", "TableHeaderCustom")
        ]]

        for item in hotspots:

            hotspot_data.append([
                P(item.get("test_case_id")),
                P(item.get("test_case_title")),
                P(item.get("failure_count")),
                P(item.get("failed_count")),
                P(item.get("timed_out_count")),
                P(item.get("error_count"))
            ])

        story.append(make_table(
            hotspot_data,
            [23 * mm, 80 * mm, 17 * mm, 17 * mm, 20 * mm, 20 * mm]
        ))

    else:

        story.append(Paragraph(
            "No failed, timed-out or errored test results were recorded "
            "during the selected reporting period.",
            styles["BodyCustom"]
        ))

    # -----------------------------------------------
    # 6. HEALTH INDICATORS
    # -----------------------------------------------

    story.append(Paragraph(
        "6. Quality Health Indicators",
        styles["SectionHeadingCustom"]
    ))

    if indicators:

        indicator_data = [[
            P("Indicator", "TableHeaderCustom"),
            P("Value", "TableHeaderCustom"),
            P("Status", "TableHeaderCustom"),
            P("Description", "TableHeaderCustom")
        ]]

        for item in indicators:

            indicator_data.append([
                P(item.get("name")),

                P(
                    display_percent(item.get("value"))
                    if item.get("value") is not None
                    else "Not available"
                ),

                P(item.get("status")),
                P(item.get("description"))
            ])

        story.append(make_table(
            indicator_data,
            [39 * mm, 26 * mm, 34 * mm, 78 * mm]
        ))

    # -----------------------------------------------
    # 7. CALCULATION METHODOLOGY
    # -----------------------------------------------

    story.append(Paragraph(
        "7. Calculation Methodology",
        styles["SectionHeadingCustom"]
    ))

    methodology = report.get("methodology") or {}

    for label, description in methodology.items():

        methodology_paragraph = Paragraph(
        f"<b>{safe_text(label.replace('_', ' ').title())}:</b> "
        f"{safe_text(description)}",
        styles["BodyCustom"]
    )

    story.append(
        KeepTogether([
            methodology_paragraph,
            Spacer(1, 4)
        ])
    )

    story.append(Spacer(1, 12))

    story.append(Paragraph(
        "End of Report",
        ParagraphStyle(
            "EndReport",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9,
            textColor=INDIGO,
            alignment=TA_CENTER
        )
    ))

    # ==================================================
    # PAGE HEADER AND FOOTER
    # ==================================================

    def draw_page(canvas, document):

        canvas.saveState()

        page_width, page_height = A4

        # Footer separator
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)

        canvas.line(
            15 * mm,
            15 * mm,
            page_width - 15 * mm,
            15 * mm
        )

        # Footer brand
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTED)

        canvas.drawString(
            15 * mm,
            10 * mm,
            "AI Autonomous Testing Studio"
        )

        # Page number
        canvas.drawRightString(
            page_width - 15 * mm,
            10 * mm,
            f"Page {document.page}"
        )

        canvas.restoreState()

    # ==================================================
    # GENERATE PDF
    # ==================================================

    doc.build(
        story,
        onFirstPage=draw_page,
        onLaterPages=draw_page
    )

    return output.getvalue()
