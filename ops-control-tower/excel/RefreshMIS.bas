Attribute VB_Name = "RefreshMIS"
Option Explicit

' Refresh every query and pivot table, recalculate, and save the Dashboard as a dated PDF
' next to the workbook.
Public Sub RefreshMIS()
    Dim pdfPath As String

    Application.ScreenUpdating = False
    On Error GoTo Failed

    ThisWorkbook.RefreshAll
    Application.CalculateUntilAsyncQueriesDone
    Application.CalculateFull

    pdfPath = ThisWorkbook.Path & Application.PathSeparator & _
              "Ops_MIS_" & Format(Date, "yyyy-mm-dd") & ".pdf"
    With ThisWorkbook.Worksheets("Dashboard")
        .PageSetup.Zoom = False
        .PageSetup.FitToPagesWide = 1
        .PageSetup.FitToPagesTall = 1
        .ExportAsFixedFormat Type:=xlTypePDF, Filename:=pdfPath
    End With

    Application.ScreenUpdating = True
    MsgBox "MIS refreshed. PDF saved to " & pdfPath, vbInformation
    Exit Sub

Failed:
    Application.ScreenUpdating = True
    MsgBox "Refresh failed: " & Err.Description, vbExclamation
End Sub

' Run once: puts the Refresh button on the Dashboard.
Public Sub AddRefreshButton()
    With ThisWorkbook.Worksheets("Dashboard").Buttons.Add(560, 30, 110, 28)
        .Caption = "Refresh MIS"
        .OnAction = "RefreshMIS"
    End With
End Sub
