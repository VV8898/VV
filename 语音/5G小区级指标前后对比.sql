SELECT 
    -- t1.`开始时间`,
    t1.`起呼NCI`,
    -- 前
    ROUND(t1.`RTP上行丢包数`,2) AS `RTP上行丢包数`,
    ROUND(t1.`RTP上行期望包数`,2) AS `RTP上行期望包数`,
    ROUND((t1.`RTP上行丢包数`/t2.`RTP上行期望包数`),4) AS `RTP上行丢包率(%)`,
    ROUND(t1.`RTP下行丢包数`,2) AS `RTP下行丢包数`,
    ROUND(t1.`RTP下行期望包数`,2) AS `RTP下行期望包数`,
    ROUND((t1.`RTP下行丢包数`/t2.`RTP下行期望包数`),4) AS `RTP下行丢包率(%)`,
    ROUND(t1.`VoNR语音本端无线单通通话数`,2) AS `VoNR语音本端无线单通通话数`,
    ROUND(t1.`VoNR语音通话总数`,2) AS `VoNR语音通话总数`,
    ROUND((t1.`VoNR语音本端无线单通通话数`/t2.`VoNR语音通话总数`),4) AS `VoNR语音本端无线单通率(%)`  ,
    -- 后
    ROUND(t2.`RTP上行丢包数`,2) AS `RTP上行丢包数（后）`,
    ROUND(t2.`RTP上行期望包数`,2) AS `RTP上行期望包数（后）`,
    ROUND((t2.`RTP上行丢包数`/t2.`RTP上行期望包数`),4) AS `RTP上行丢包率(%)（后）`,
    ROUND(t2.`RTP下行丢包数`,2) AS `RTP下行丢包数（后）`,
    ROUND(t2.`RTP下行期望包数`,2) AS `RTP下行期望包数（后）`,
    ROUND((t2.`RTP下行丢包数`/t2.`RTP下行期望包数`),4) AS `RTP下行丢包率(%)（后）`,
    ROUND(t2.`VoNR语音本端无线单通通话数`,2) AS `VoNR语音本端无线单通通话数（后）`,
    ROUND(t2.`VoNR语音通话总数`,2) AS `VoNR语音通话总数`,
    ROUND((t2.`VoNR语音本端无线单通通话数`/t2.`VoNR语音通话总数`),4) AS `VoNR语音本端无线单通率(%)（后）`   
  
    
FROM 
    (
        SELECT 
        -- `开始时间`,
        `起呼NCI`, 
        AVG(`vonr媒体会话指标小区分析`.`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`vonr媒体会话指标小区分析`.`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        AVG(`vonr媒体会话指标小区分析`.`VoNR语音通话总数`) AS `VoNR语音通话总数`
        FROM `vonr媒体会话指标小区分析`
        WHERE `开始时间` BETWEEN '2026-05-22' AND '2026-05-28' AND `起呼NCI` IN (SELECT temp.id FROM temp)
        
        
        GROUP BY `起呼NCI`-- ,`开始时间`
    ) t1
INNER JOIN 
    (
        SELECT 
        -- `开始时间`,
        `起呼NCI`, 
        AVG(`vonr媒体会话指标小区分析`.`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`vonr媒体会话指标小区分析`.`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        AVG(`vonr媒体会话指标小区分析`.`VoNR语音通话总数`) AS `VoNR语音通话总数`
        FROM `vonr媒体会话指标小区分析`
        WHERE `开始时间` BETWEEN '2026-05-29' AND '2026-06-04' AND `起呼NCI` IN (SELECT temp.id FROM temp)
        
        GROUP BY `起呼NCI`-- ,`开始时间`
        
    ) t2 
    ON t1.`起呼NCI` = t2.`起呼NCI` -- AND t1.`开始时间` = t2.`开始时间`
GROUP BY t1.`起呼NCI`-- ,t1.`开始时间`;