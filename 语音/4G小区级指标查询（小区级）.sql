SELECT 
    t1.`开始时间`,
    t1.`S1AP ECI`,
    CONCAT_WS('-', '460-00', t1.`S1AP ECI` DIV 256, MOD(t1.`S1AP ECI`, 256)) AS 'CGI',
    ROUND(t1.`应答次数`,0) AS `应答次数`,
    ROUND(t1.`VoLTE 掉话次数`,0) AS `VoLTE 掉话次数`,
    ROUND((t1.`VoLTE 掉话次数` / t1.`应答次数`),4) AS `VoLTE 掉话率(%)`,
    ROUND(t2.`VoLTE_RTP上行丢包数`,0) AS `VoLTE_RTP上行丢包数`,
    ROUND(t2.`VoLTE_RTP上行期望包数`,0) AS `VoLTE_RTP上行期望包数`,
    ROUND((t2.`VoLTE_RTP上行丢包数`/t2.`VoLTE_RTP上行期望包数`),4) AS `RTP上行丢包率(%)`,
    ROUND(t2.`VoLTE_RTP下行丢包数`,0) AS `VoLTE_RTP下行丢包数`,
    ROUND(t2.`VoLTE_RTP下行期望包数`,0) AS `VoLTE_RTP下行期望包数`,
    ROUND((t2.`VoLTE_RTP下行丢包数`/t2.`VoLTE_RTP下行期望包数`),4) AS `RTP下行丢包率(%)`,
    ROUND(t2.`VoLTE语音本端无线单通通话数`,0) AS `VoLTE语音本端无线单通通话数`,
    ROUND(t2.`VoLTE语音通话总数`,0) AS `VoLTE语音通话总数`,
    ROUND((t2.`VoLTE语音本端无线单通通话数`/t2.`VoLTE语音通话总数`),4) AS `VoLTE语音本端无线单通率(%)`,
    ROUND(t3.`RTP上行丢包数`,0) AS `EPS FB_RTP上行丢包数`,
    ROUND(t3.`RTP上行期望包数`,0) AS `EPS FB_RTP上行期望包数`,
    ROUND((t3.`RTP上行丢包数`/t3.`RTP上行期望包数`),4) AS `EPS FB_RTP上行丢包率(%)`,
    ROUND(t3.`RTP下行丢包数`,0) AS `EPS FB_RTP下行丢包数`,
    ROUND(t3.`RTP下行期望包数`,0) AS `EPS FB_RTP下行期望包数`,
    ROUND((t3.`RTP下行丢包数`/t3.`RTP下行期望包数`),4) AS `EPS FB_RTP下行丢包率(%)`,
    ROUND(t3.`EPS FB语音本端无线单通通话数`,0) AS `EPS FB语音本端无线单通通话数`,
    ROUND(t3.`EPS FB语音通话总数`,0) AS `EPS FB语音通话总数`,
    ROUND((t3.`EPS FB语音本端无线单通通话数`/t3.`EPS FB语音通话总数`),4) AS `EPS FB语音本端无线单通率(%)`
    
FROM 
    (
        SELECT 
        `开始时间`,
        `S1AP ECI`,
        
        AVG(`应答次数`) AS `应答次数`,
        AVG(`VoLTE 掉话次数`) AS `VoLTE 掉话次数`
        FROM `kpi小区分析`
        WHERE `开始时间` BETWEEN '2026-12-01' AND '2026-12-27'
          AND `S1AP ECI` IN (49915396,49915394,49915393,49915395,49915397,49915398,49915399,49915400

              
          )
        
        GROUP BY `开始时间`, `S1AP ECI`
    ) t1
INNER JOIN 
    (
        SELECT 
        `开始时间`,
        `S1AP ECI`,
        AVG(`RTP上行期望包数`) AS `VoLTE_RTP上行期望包数`,
        AVG(`RTP上行丢包数`) AS `VoLTE_RTP上行丢包数`,
        AVG(`RTP下行期望包数`) AS `VoLTE_RTP下行期望包数`,
        AVG(`RTP下行丢包数`) AS `VoLTE_RTP下行丢包数`,
        AVG(`VoLTE语音通话总数`) AS `VoLTE语音通话总数`,
        AVG(`VoLTE语音本端无线单通通话数`) AS `VoLTE语音本端无线单通通话数`
        FROM `媒体会话指标小区分析`
        WHERE `开始时间` BETWEEN '2026-12-01' AND '2026-12-27'
        AND `S1AP ECI` IN (49915396,49915394,49915393,49915395,49915397,49915398,49915399,49915400


              
          )
         GROUP BY `开始时间`, `S1AP ECI`  
    ) t2 
    ON t1.`开始时间` = t2.`开始时间` 
   AND t1.`S1AP ECI` = t2.`S1AP ECI`
LEFT JOIN 
    (
        SELECT 
        `开始时间`,
        `S1AP ECI`,
        AVG(`epsfb媒体小区分析`.`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`epsfb媒体小区分析`.`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`epsfb媒体小区分析`.`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`epsfb媒体小区分析`.`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`epsfb媒体小区分析`.`EPS FB语音通话总数`) AS `EPS FB语音通话总数`,
        AVG(`epsfb媒体小区分析`.`EPS FB语音本端无线单通通话数`) AS `EPS FB语音本端无线单通通话数`
        FROM `epsfb媒体小区分析`
        WHERE `开始时间` BETWEEN '2026-12-01' AND '2026-12-27'
        AND `S1AP ECI` IN (49915396,49915394,49915393,49915395,49915397,49915398,49915399,49915400


          )
         GROUP BY `开始时间`, `S1AP ECI`  
    ) t3 
    ON t1.`开始时间` = t3.`开始时间` 
   AND t1.`S1AP ECI` = t3.`S1AP ECI`
ORDER BY t1.`开始时间`,`S1AP ECI`;