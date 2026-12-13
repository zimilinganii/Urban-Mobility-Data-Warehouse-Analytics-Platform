# NYC Yellow Taxi | January 2009

Open Mobility.pbip in Power BI Desktop. Use Windows authentication for .\SQLEXPRESS and UrbanMobilityDW_DEV. Credentials stay local. The report uses DirectQuery, so keep SQL Server running. The report and semantic model folders must stay beside the project file. Save a copy as a PBIX in Desktop if desired.

## Refresh the source

From the repository root with pandas, pyarrow, pyodbc and Microsoft ODBC Driver 18 installed, run

    .venv\Scripts\python.exe -B src\urban_mobility\loading\tlc_preview.py

The input is the first 50,000 records in data/bronze/yellow_taxi/year=2009/month=01/source.parquet from the [NYC TLC archive](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page). This ordered sample may overrepresent some vendors and days. Do not extrapolate to the whole month.

Python parses timestamps, standardises payment labels, computes duration and rounds money to cents. It keeps zero distances and zero durations for investigation. Rejected rows retain the first failed check and the one-based Bronze row number. Exact duplicates are checked within this extract only. SQL stores one fact per accepted source record with vendor and payment keys. The database must already exist. The first run creates tables and views under tlc_preview. TrustServerCertificate is used only for the local development ODBC connection.

Each run appends a batch for audit. The two report views select only the latest batch, so rerunning the sample does not double the dashboard totals. Refresh visuals in Desktop after each load.

## Check the numbers

Trip overview shows accepted trips by pickup day and hour. Select a vendor or payment bar to filter the other visuals. Total charged includes all recorded components of Total_Amt. Average fare uses Fare_Amt alone. Load quality counts all source rows independently of trip selections.

    SELECT COUNT(*) AS Trips, SUM(Total) AS Charges FROM tlc_preview.Trips;
    SELECT * FROM tlc_preview.Quality;
    SELECT TOP (20) * FROM tlc_preview.Rejected ORDER BY BatchID DESC, SourceRow;

The initial run loaded 49,028 trips with $508,868.20 in charges. All 972 rejected rows had negative duration. The sample acceptance rate was 98.06%.
