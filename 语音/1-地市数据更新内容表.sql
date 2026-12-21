-- 更新日期及时数据
UPDATE `5gsaims业务地市指标分析` 
SET `日期` = COALESCE(DATE(`开始时间`), SUBSTRING_INDEX(`开始时间`, ' ', 1));
UPDATE `5gsaims业务地市指标分析` 
SET `时` = SUBSTRING_INDEX(`开始时间`, ' ', -1);
-- 更新周
UPDATE `5gsaims业务地市指标分析` a
JOIN `周表` b 
    ON a.`日期` = b.`日期`
SET a.`周` = b.`周`;
-- 更新月
 UPDATE `5gsaims业务地市指标分析`
 SET `月` = DATE_FORMAT(`开始时间`, '%m');

UPDATE `EPSFB媒体地市分析` 
SET `日期` = COALESCE(DATE(`开始时间`), SUBSTRING_INDEX(`开始时间`, ' ', 1));
UPDATE `EPSFB媒体地市分析` 
SET `时` = SUBSTRING_INDEX(`开始时间`, ' ', -1);
-- 更新周
UPDATE `epsfb媒体地市分析` a
JOIN `周表` b 
    ON a.`日期` = b.`日期`
SET a.`周` = b.`周`;
-- 更新月
 UPDATE `epsfb媒体地市分析`
 SET `月` = DATE_FORMAT(`开始时间`, '%m');

UPDATE `KPI地市分析` 
SET `日期` = COALESCE(DATE(`开始时间`), SUBSTRING_INDEX(`开始时间`, ' ', 1));
UPDATE `KPI地市分析` 
SET `时` = SUBSTRING_INDEX(`开始时间`, ' ', -1);
-- 更新周
UPDATE `kpi地市分析` a
JOIN `周表` b 
    ON a.`日期` = b.`日期`
SET a.`周` = b.`周`;
-- 更新月
 UPDATE `kpi地市分析`
 SET `月` = DATE_FORMAT(`开始时间`, '%m');
 
UPDATE `VoNR媒体会话指标地市分析` 
SET `日期` = COALESCE(DATE(`开始时间`), SUBSTRING_INDEX(`开始时间`, ' ', 1));
UPDATE `VoNR媒体会话指标地市分析` 
SET `时` = SUBSTRING_INDEX(`开始时间`, ' ', -1);
-- 更新周
UPDATE `vonr媒体会话指标地市分析` a
JOIN `周表` b 
    ON a.`日期` = b.`日期`
SET a.`周` = b.`周`;
-- 更新月
 UPDATE `vonr媒体会话指标地市分析`
 SET `月` = DATE_FORMAT(`开始时间`, '%m');

UPDATE `媒体会话指标地市分析` 
SET `日期` = COALESCE(DATE(`开始时间`), SUBSTRING_INDEX(`开始时间`, ' ', 1));
UPDATE `媒体会话指标地市分析` 
SET `时` = SUBSTRING_INDEX(`开始时间`, ' ', -1);
-- 更新周
UPDATE `媒体会话指标地市分析` a
JOIN `周表` b 
    ON a.`日期` = b.`日期`
SET a.`周` = b.`周`;
-- 更新月
 UPDATE `媒体会话指标地市分析`
 SET `月` = DATE_FORMAT(`开始时间`, '%m');

