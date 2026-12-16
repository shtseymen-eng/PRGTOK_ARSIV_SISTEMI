from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import motor as m
vin="NP9ABC12345678901"
t9="ADR Uygunluk Belgesi\n3. Araç Tanım No: "+vin+"\n4. Tescil Numarası: 41 ABC 123"
sert="Tank Muayene Sertifikası\nŞasi No: "+vin+"\nTEST PRESSURE\nTank Kodu: L4BH"
for bas in ("Tescil No","Plaka Numarası","Registration No","Tescil Numarası","Plaka"):
    assert m.plaka_bul("34 AB 1234\n"+bas+":\n41-ABC-123")=="41ABC123",bas
assert m.plaka_bul(t9)=="41ABC123"
assert m.sasi_bul(t9)==vin
assert not m.plaka_bul("Araç Tanım No: "+vin)
assert not m.plaka_bul("Plaka: 41 ABC 123\nTescil No: 34 AB 1234")
for x,t in [(t9,'T9'),(sert,m.SERTIFIKA),("Şasi No: "+vin,m.SERTIFIKA),("TÜVTÜRK Araç Muayene Raporu "+vin+" TEST PRESSURE","FENNI MUAYENE"),("TANK CONTAINER PERIODIC INSPECTION REPORT TEST PRESSURE","TANK BASINC RAPORU"),("Araç Tescil Belgesi Şasi No: "+vin,"RUHSAT")]:
    assert m.belge_turu_bul(x)==t,(x,m.belge_turu_bul(x))
with TemporaryDirectory() as tmp:
    root=m.klasorleri_hazirla(tmp)
    for n,x in enumerate([t9,sert,t9.replace("41 ABC 123",""),t9+"\nValid until: 01.01.2020",sert]):
        folder=root if n!=4 else root/m.TARIHI_GECMIS/"TANK BASINC RAPORU"
        folder.mkdir(parents=True,exist_ok=True)
        (folder/f"test{n}.pdf").write_text(x,encoding="utf-8")
    with patch.object(m,"_belge_oku",lambda p,ikinci=False:(p.read_text(encoding="utf-8"),False)):
        df=m.tum_dosyalari_yeniden_tara(root)
        print(df[["Belge Türü","Plaka","Şasi No","İşlem Durumu","Hata"]].to_string(index=False))
        assert len(list(root.rglob("*.pdf")))==5
        for folder in (root,root/m.TARIHI_GECMIS):
            assert list((folder/"T9").glob("41ABC123 "+vin+"*.pdf"))
            assert list((folder/m.SERTIFIKA).glob(vin+"*.pdf"))
        assert (root/"OKUNAMAYAN PDF"/"test2.pdf").is_file()
print("OK")

if __name__ == "__main__":
    import fitz
    import main
    from PIL import Image, ImageDraw, ImageFont
    from io import BytesIO
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        im=Image.new("RGB",(1500,1700),"white")
        draw=ImageDraw.Draw(im)
        font=ImageFont.truetype("arial.ttf",46)
        for i,line in enumerate(["ADR UYGUNLUK BELGESI","3. Vehicle Identification No: "+vin,"4. Registration No: 41 ABC 123"]):
            draw.text((85,100+i*110),line,font=font,fill="black")
        im.save(root/"scan.pdf",resolution=180)
        df=m.klasor_tara(root)
        print(df.to_string())
        assert df.iloc[0]["Plaka"]=="41ABC123" and df.iloc[0]["Belge Türü"]=="T9"
    app=main.PRGTOKApp()
    app.update()
    app.tablo_doldur(df)
    app.update()
    errors=[]
    app.report_callback_exception=lambda exc,val,tb: errors.append(str(val))
    app.after(1500, app.quit)
    app.mainloop()
    for w in (app,app.main,app.table_frame,app.tree):
        print(w.winfo_geometry(),w.winfo_ismapped())
    assert not errors,errors
    assert app.tree.winfo_ismapped() and app.tree.winfo_height()>120
    assert app.status.winfo_y()+app.status.winfo_height()<=app.main.winfo_height()
    app.tablo_doldur(m.pd.concat([df]*301, ignore_index=True))
    app._sayfa_goster(1)
    assert len(app.tree.get_children())==1
    assert app.banner.winfo_ismapped() and hasattr(app,"banner_photo")
    app.state("normal")
    app.update()
    app.geometry("1266x960+0+0")
    app._ilerleme_goster()
    app.update()
    print("Layout",app.winfo_geometry(),app.banner.winfo_geometry(),app.cat_host.winfo_geometry(),app.tree.winfo_geometry())
    assert app.banner.winfo_height()>=35 and app.tree.winfo_height()>80
    if app.winfo_height()>=900:
        assert app.banner.winfo_height()>=110
        assert app.cat_host.winfo_height()>=175
        assert app.tree.winfo_height()<app.winfo_height()*.5
        last=list(app.cat_labels.values())[-1]
        assert last.winfo_rooty()+last.winfo_height()<=app.cat_host.winfo_rooty()+app.cat_host.winfo_height()
    assert not errors,errors
    app.destroy()
