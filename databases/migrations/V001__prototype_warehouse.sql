/*
    First physical warehouse slice.
    Grain: one row in dw.FactTrip represents one accepted completed taxi trip.
    This migration mirrors the local prototype in prototype/run_demo.py.
*/

IF SCHEMA_ID(N'dw') IS NULL EXEC(N'CREATE SCHEMA dw');
IF SCHEMA_ID(N'audit') IS NULL EXEC(N'CREATE SCHEMA audit');
IF SCHEMA_ID(N'analytics') IS NULL EXEC(N'CREATE SCHEMA analytics');
GO

IF OBJECT_ID(N'dw.DimDate', N'U') IS NULL
BEGIN
    CREATE TABLE dw.DimDate
    (
        DateKey       int           NOT NULL CONSTRAINT PK_DimDate PRIMARY KEY,
        FullDate      date          NOT NULL CONSTRAINT UQ_DimDate_FullDate UNIQUE,
        CalendarYear  smallint      NOT NULL,
        CalendarMonth tinyint       NOT NULL,
        CalendarDay   tinyint       NOT NULL,
        DayName       varchar(9)    NOT NULL
    );
END;
GO

IF OBJECT_ID(N'dw.DimTime', N'U') IS NULL
BEGIN
    CREATE TABLE dw.DimTime
    (
        TimeKey int        NOT NULL CONSTRAINT PK_DimTime PRIMARY KEY,
        HourNo  tinyint    NOT NULL,
        MinuteNo tinyint   NOT NULL,
        SecondNo tinyint   NOT NULL
    );
END;
GO

IF OBJECT_ID(N'dw.DimVendor', N'U') IS NULL
BEGIN
    CREATE TABLE dw.DimVendor
    (
        VendorKey int IDENTITY(1,1) NOT NULL CONSTRAINT PK_DimVendor PRIMARY KEY,
        VendorName varchar(50) NOT NULL CONSTRAINT UQ_DimVendor_VendorName UNIQUE
    );
END;
GO

IF OBJECT_ID(N'dw.DimPaymentType', N'U') IS NULL
BEGIN
    CREATE TABLE dw.DimPaymentType
    (
        PaymentTypeKey int IDENTITY(1,1) NOT NULL CONSTRAINT PK_DimPaymentType PRIMARY KEY,
        PaymentType varchar(50) NOT NULL CONSTRAINT UQ_DimPaymentType_PaymentType UNIQUE
    );
END;
GO

IF OBJECT_ID(N'dw.FactTrip', N'U') IS NULL
BEGIN
    CREATE TABLE dw.FactTrip
    (
        TripKey            bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_FactTrip PRIMARY KEY,
        TripBusinessKey    varchar(40) NOT NULL CONSTRAINT UQ_FactTrip_BusinessKey UNIQUE,
        PickupDateKey      int NOT NULL,
        DropoffDateKey     int NOT NULL,
        PickupTimeKey      int NOT NULL,
        DropoffTimeKey     int NOT NULL,
        VendorKey          int NOT NULL,
        PaymentTypeKey     int NOT NULL,
        PassengerCount     int NULL,
        TripDistance       decimal(18,4) NULL,
        DurationMinutes    decimal(18,2) NULL,
        FareAmount         decimal(18,2) NULL,
        SurchargeAmount    decimal(18,2) NULL,
        MtaTaxAmount       decimal(18,2) NULL,
        TipAmount          decimal(18,2) NULL,
        TollsAmount        decimal(18,2) NULL,
        TotalAmount        decimal(18,2) NULL,
        PickupLongitude    decimal(10,6) NULL,
        PickupLatitude     decimal(10,6) NULL,
        DropoffLongitude   decimal(10,6) NULL,
        DropoffLatitude    decimal(10,6) NULL,
        SourceFile         varchar(500) NOT NULL,
        SourceRowNumber    bigint NOT NULL,
        CONSTRAINT FK_FactTrip_PickupDate FOREIGN KEY (PickupDateKey) REFERENCES dw.DimDate(DateKey),
        CONSTRAINT FK_FactTrip_DropoffDate FOREIGN KEY (DropoffDateKey) REFERENCES dw.DimDate(DateKey),
        CONSTRAINT FK_FactTrip_PickupTime FOREIGN KEY (PickupTimeKey) REFERENCES dw.DimTime(TimeKey),
        CONSTRAINT FK_FactTrip_DropoffTime FOREIGN KEY (DropoffTimeKey) REFERENCES dw.DimTime(TimeKey),
        CONSTRAINT FK_FactTrip_Vendor FOREIGN KEY (VendorKey) REFERENCES dw.DimVendor(VendorKey),
        CONSTRAINT FK_FactTrip_PaymentType FOREIGN KEY (PaymentTypeKey) REFERENCES dw.DimPaymentType(PaymentTypeKey)
    );
END;
GO

IF OBJECT_ID(N'audit.PipelineRun', N'U') IS NULL
BEGIN
    CREATE TABLE audit.PipelineRun
    (
        RunId           varchar(80) NOT NULL CONSTRAINT PK_PipelineRun PRIMARY KEY,
        PipelineName    varchar(100) NOT NULL,
        Status          varchar(20) NOT NULL,
        SourceFile      varchar(500) NOT NULL,
        RowsRead        bigint NOT NULL,
        RowsAccepted    bigint NOT NULL,
        RowsRejected    bigint NOT NULL,
        RowsLoaded      bigint NOT NULL,
        StartedAtUtc    datetime2(3) NOT NULL,
        FinishedAtUtc   datetime2(3) NOT NULL
    );
END;
GO

CREATE OR ALTER VIEW analytics.vw_TripDaily
AS
SELECT
    d.FullDate,
    d.CalendarYear,
    d.CalendarMonth,
    COUNT_BIG(*) AS TripCount,
    SUM(f.TotalAmount) AS TotalRevenue,
    AVG(f.FareAmount) AS AverageFare,
    AVG(f.TripDistance) AS AverageDistance,
    AVG(f.DurationMinutes) AS AverageDuration
FROM dw.FactTrip AS f
JOIN dw.DimDate AS d
  ON d.DateKey = f.PickupDateKey
GROUP BY
    d.FullDate,
    d.CalendarYear,
    d.CalendarMonth;
GO

